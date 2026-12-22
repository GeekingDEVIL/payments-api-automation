"""Shared fixtures. Every test gets its own merchant, so tests are independent and safe to run in parallel.
Test data is deliberately left in the sandbox after a run: it is the audit trail for a failure."""

from __future__ import annotations

import logging
import platform
from collections.abc import Iterator
from pathlib import Path

import allure
import pytest

from payments_api import __version__
from payments_api.clients import AdminClient, PaymentsApi
from payments_api.config import Settings, get_settings
from payments_api.factories import merchant_payload
from payments_api.http import ApiClient
from payments_api.models import Wallet
from payments_api.receiver import WebhookReceiver
from payments_api.schema import OpenApiContract

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")


@pytest.fixture(scope="session")
def settings() -> Settings:
    return get_settings()


@pytest.fixture(scope="session", autouse=True)
def allure_environment(settings: Settings, request: pytest.FixtureRequest) -> None:
    results_dir = request.config.getoption("--alluredir")
    if not results_dir:
        return
    path = Path(results_dir)
    path.mkdir(parents=True, exist_ok=True)
    categories = Path(__file__).resolve().parent.parent / "allure" / "categories.json"
    if categories.exists():
        (path / "categories.json").write_text(categories.read_text())
    (path / "environment.properties").write_text(
        "\n".join(
            [
                f"api.base.url={settings.api_base_url}",
                f"suite.version={__version__}",
                f"python={platform.python_version()}",
                f"platform={platform.platform()}",
            ]
        )
    )


@pytest.fixture(scope="session")
def anon_http(settings: Settings) -> Iterator[ApiClient]:
    """No credentials: used for health checks and authentication tests."""
    client = ApiClient(
        settings.api_base_url, timeout=settings.api_timeout_seconds, trust_env=settings.api_trust_env
    )
    yield client
    client.close()


@pytest.fixture(scope="session")
def admin(anon_http: ApiClient, settings: Settings) -> AdminClient:
    return AdminClient(anon_http, settings.api_admin_key)


@pytest.fixture
def api(anon_http: ApiClient, admin: AdminClient) -> Iterator[PaymentsApi]:
    """A freshly provisioned merchant with its own API key."""
    merchant = admin.create_merchant_ok(**merchant_payload())
    assert merchant.api_key, "admin endpoint did not return an API key"
    allure.dynamic.parameter("merchant_id", merchant.id)
    client = PaymentsApi(anon_http, merchant.api_key, merchant)
    yield client
    client.close()


@pytest.fixture
def other_api(anon_http: ApiClient, admin: AdminClient) -> Iterator[PaymentsApi]:
    """A second merchant for isolation tests."""
    merchant = admin.create_merchant_ok(**merchant_payload())
    client = PaymentsApi(anon_http, merchant.api_key or "", merchant)
    yield client
    client.close()


@pytest.fixture
def usdt_wallet(api: PaymentsApi) -> Wallet:
    return api.funded_wallet("USDT", "1000")


@pytest.fixture
def eur_wallet(api: PaymentsApi) -> Wallet:
    return api.funded_wallet("EUR", "1000")


@pytest.fixture
def receiver(settings: Settings) -> Iterator[WebhookReceiver]:
    server = WebhookReceiver(public_host=settings.webhook_public_host).start()
    yield server
    server.stop()


@pytest.fixture
def flaky_receiver(settings: Settings) -> Iterator[WebhookReceiver]:
    """Fails the first attempt of every event with HTTP 500, then accepts."""
    server = WebhookReceiver(public_host=settings.webhook_public_host, fail_first_attempts=1).start()
    yield server
    server.stop()


@pytest.fixture(scope="session")
def contract(anon_http: ApiClient) -> OpenApiContract:
    return OpenApiContract(anon_http.get("/openapi.json").assert_status(200).json())
