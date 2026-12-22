"""The sandbox can be told to misbehave. These tests check the failure modes a client must survive,
and that the sandbox itself reports them consistently."""

import allure
import httpx
import pytest

from payments_api.clients import PaymentsApi
from payments_api.schemas import assert_matches

pytestmark = [
    pytest.mark.resilience,
    pytest.mark.regression,
    allure.feature("Resilience"),
    allure.story("Fault injection"),
]


def test_forced_server_error_uses_the_standard_envelope(api: PaymentsApi) -> None:
    response = api.http.get("/v1/wallets", headers={"X-Sandbox-Scenario": "server_error"}).assert_error(
        500, "sandbox_forced_error"
    )
    assert_matches(response.json(), "error")
    assert response.error["request_id"] == response.headers["X-Request-Id"]


def test_forced_rate_limit_tells_the_client_when_to_retry(api: PaymentsApi) -> None:
    response = api.http.get("/v1/wallets", headers={"X-Sandbox-Scenario": "rate_limited"}).assert_error(
        429, "rate_limited"
    )
    assert response.error["details"]["retry_after_seconds"] > 0


def test_malformed_json_scenario_returns_unparseable_body(api: PaymentsApi) -> None:
    response = api.http.get("/v1/wallets", headers={"X-Sandbox-Scenario": "malformed_json"}).assert_status(
        200
    )
    with pytest.raises(ValueError):
        response.json()


def test_timeout_scenario_exceeds_a_short_client_timeout(api: PaymentsApi) -> None:
    impatient = httpx.Client(
        base_url=api.http.base_url, headers=dict(api.http._client.headers), timeout=0.5, trust_env=False
    )
    with pytest.raises(httpx.ReadTimeout):
        impatient.get("/v1/wallets", headers={"X-Sandbox-Scenario": "timeout"})


def test_unknown_scenario_lists_the_supported_ones(api: PaymentsApi) -> None:
    response = api.http.get("/v1/wallets", headers={"X-Sandbox-Scenario": "chaos_monkey"}).assert_error(
        400, "unknown_scenario"
    )
    assert set(response.error["details"]["supported"]) >= {
        "server_error",
        "timeout",
        "rate_limited",
        "malformed_json",
    }


def test_scenario_header_does_not_touch_state(api: PaymentsApi) -> None:
    wallet = api.funded_wallet("USDT", "10")
    api.http.post(
        "/v1/deposits",
        {"wallet_id": wallet.id, "amount": "5"},
        headers={"X-Sandbox-Scenario": "server_error"},
    ).assert_status(500)
    assert api.deposits.list(wallet_id=wallet.id).assert_status(200).meta["total"] == 1, (
        "a forced failure must not create records"
    )


def test_scenarios_require_authentication_first(api: PaymentsApi) -> None:
    # Fault injection is a merchant feature: an anonymous caller gets 401, not the forced 500.
    api.http.with_headers(**{"X-API-Key": "bad"}).get(
        "/v1/wallets", headers={"X-Sandbox-Scenario": "server_error"}
    ).assert_error(401, "unauthorized")
