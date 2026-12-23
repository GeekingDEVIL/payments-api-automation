"""Thin HTTP layer: one place for logging, Allure attachments, timing and the response envelope."""

from __future__ import annotations

import contextlib
import json
import logging
import re
import time
from typing import Any

import allure
import httpx

log = logging.getLogger("payments_api")

REDACTED_HEADERS = {"x-api-key", "x-admin-key", "authorization"}


REDACTED_FIELDS = ("api_key", "admin_key", "secret", "signing_secret")
_SECRET_FIELD = re.compile(r'("(?:' + "|".join(REDACTED_FIELDS) + r')"\s*:\s*")([^"]*)"')
_KEY_TOKEN = re.compile(r"\bsk_(?:test|live)_[A-Za-z0-9_-]{8,}")


def _redact(headers: httpx.Headers | dict[str, str]) -> dict[str, str]:
    return {k: ("***" if k.lower() in REDACTED_HEADERS else v) for k, v in dict(headers).items()}


def _redact_body(text: str) -> str:
    """Mask credentials in a serialised body before it is written to a report.

    Reports are published, so an API key issued during a test must never appear in them: the key
    is shown by its prefix only, which is still enough to tell merchants apart when reading a failure.
    """
    text = _SECRET_FIELD.sub(lambda m: f'{m.group(1)}{m.group(2)[:8]}***"', text)
    return _KEY_TOKEN.sub(lambda m: m.group(0)[:8] + "***", text)


class ApiResponse:
    """Wraps httpx.Response with the conventions of the API under test (data / error envelopes)."""

    def __init__(self, raw: httpx.Response, elapsed_ms: float):
        self.raw = raw
        self.elapsed_ms = elapsed_ms

    @property
    def status(self) -> int:
        return self.raw.status_code

    @property
    def headers(self) -> httpx.Headers:
        return self.raw.headers

    @property
    def text(self) -> str:
        return self.raw.text

    def json(self) -> Any:
        return self.raw.json()

    @property
    def data(self) -> Any:
        return self.json()["data"]

    @property
    def meta(self) -> dict[str, Any]:
        return self.json()["meta"]

    @property
    def error(self) -> dict[str, Any]:
        return self.json()["error"]

    def assert_status(self, expected: int) -> ApiResponse:
        assert self.status == expected, (
            f"Expected HTTP {expected} for {self.raw.request.method} {self.raw.request.url}, "
            f"got {self.status}: {self.text[:500]}"
        )
        return self

    def assert_error(self, status: int, code: str) -> ApiResponse:
        self.assert_status(status)
        assert self.error["code"] == code, f"Expected error code '{code}', got {self.error}"
        return self

    def __repr__(self) -> str:
        return f"<ApiResponse {self.status} {self.raw.request.method} {self.raw.request.url.path}>"


class ApiClient:
    def __init__(
        self,
        base_url: str,
        headers: dict[str, str] | None = None,
        timeout: float = 10.0,
        trust_env: bool = False,
    ):
        self.base_url = base_url
        self._client = httpx.Client(
            base_url=base_url,
            headers=headers or {},
            timeout=timeout,
            trust_env=trust_env,
            follow_redirects=False,
        )

    def with_headers(self, **headers: str) -> ApiClient:
        # httpx lower-cases header names; normalise ours too so an override replaces instead of duplicating.
        merged = {**dict(self._client.headers), **{k.lower(): v for k, v in headers.items()}}
        return ApiClient(self.base_url, merged, self._client.timeout.read or 10.0, self._client.trust_env)

    def close(self) -> None:
        self._client.close()

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any | None = None,
        params: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> ApiResponse:
        title = f"{method} {path}"
        with allure.step(title):
            started = time.perf_counter()
            raw = self._client.request(method, path, json=json_body, params=params, headers=headers)
            elapsed_ms = (time.perf_counter() - started) * 1000
            response = ApiResponse(raw, elapsed_ms)
            self._attach(raw, elapsed_ms)
            log.info("%s %s -> %s (%.0f ms)", method, raw.url, raw.status_code, elapsed_ms)
            return response

    def get(self, path: str, **kw: Any) -> ApiResponse:
        return self.request("GET", path, **kw)

    def post(self, path: str, json_body: Any | None = None, **kw: Any) -> ApiResponse:
        return self.request("POST", path, json_body=json_body, **kw)

    def delete(self, path: str, **kw: Any) -> ApiResponse:
        return self.request("DELETE", path, **kw)

    @staticmethod
    def _attach(raw: httpx.Response, elapsed_ms: float) -> None:
        req = raw.request
        body = req.content.decode("utf-8", "replace") if req.content else ""
        with contextlib.suppress(ValueError):
            body = json.dumps(json.loads(body), indent=2) if body else ""
        try:
            resp_body = json.dumps(raw.json(), indent=2)
        except ValueError:
            resp_body = raw.text[:4000]
        record = (
            f"{req.method} {req.url}\n"
            f"Request headers: {json.dumps(_redact(req.headers), indent=2)}\n"
            f"Request body:\n{_redact_body(body)}\n\n"
            f"HTTP {raw.status_code} in {elapsed_ms:.0f} ms\n"
            f"Response headers: {json.dumps(dict(raw.headers), indent=2)}\n"
            f"Response body:\n{_redact_body(resp_body)}\n"
        )
        allure.attach(
            record,
            name=f"{req.method} {req.url.path} -> {raw.status_code}",
            attachment_type=allure.attachment_type.TEXT,
        )
