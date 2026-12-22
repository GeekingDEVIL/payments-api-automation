"""An in-process webhook receiver. Each test gets its own server on a random port; the system under test
posts to it, and the test inspects what arrived without mocking anything."""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from payments_api import signature
from payments_api.polling import wait_until


@dataclass
class ReceivedWebhook:
    headers: dict[str, str]
    body: bytes
    responded_with: int

    @property
    def json(self) -> dict[str, Any]:
        return json.loads(self.body)

    @property
    def event_type(self) -> str:
        return self.headers.get("x-sandbox-event-type", "")

    @property
    def attempt(self) -> int:
        return int(self.headers.get("x-sandbox-attempt", "0"))

    def signature_valid(self, secret: str) -> bool:
        return signature.verify(secret, self.headers.get(signature.HEADER.lower(), ""), self.body)


@dataclass
class WebhookReceiver:
    public_host: str = "localhost"
    path: str = "/hook"
    fail_first_attempts: int = 0  # respond 500 to the first N attempts of every event
    received: list[ReceivedWebhook] = field(default_factory=list)
    _server: ThreadingHTTPServer | None = None
    _thread: threading.Thread | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def start(self) -> WebhookReceiver:
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                body = self.rfile.read(length)
                headers = {k.lower(): v for k, v in self.headers.items()}
                attempt = int(headers.get("x-sandbox-attempt", "1"))
                status = 500 if attempt <= receiver.fail_first_attempts else 200
                with receiver._lock:
                    receiver.received.append(ReceivedWebhook(headers, body, status))
                self.send_response(status)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
                self.wfile.write(b"ok" if status == 200 else b"simulated failure")

            def log_message(self, *_: Any) -> None:
                pass

        self._server = ThreadingHTTPServer(("0.0.0.0", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()

    @property
    def port(self) -> int:
        assert self._server is not None, "receiver not started"
        return self._server.server_address[1]

    @property
    def url(self) -> str:
        return f"http://{self.public_host}:{self.port}{self.path}"

    def wait_for(
        self, event_type: str, *, timeout: float, attempt: int | None = None, count: int = 1
    ) -> list[ReceivedWebhook]:
        def probe() -> list[ReceivedWebhook] | None:
            with self._lock:
                matches = [
                    r
                    for r in self.received
                    if r.event_type == event_type and (attempt is None or r.attempt == attempt)
                ]
            return matches if len(matches) >= count else None

        label = f"{count}x '{event_type}'" + (f" attempt {attempt}" if attempt else "")
        return wait_until(probe, timeout=timeout, description=f"webhook {label}")
