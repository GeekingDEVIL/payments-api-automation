import allure
import pytest

from payments_api.clients import PaymentsApi
from payments_api.factories import crypto_destination, idempotency_key
from payments_api.http import ApiClient
from payments_api.schemas import assert_matches

pytestmark = [
    pytest.mark.resilience,
    pytest.mark.regression,
    pytest.mark.negative,
    allure.feature("Resilience"),
    allure.story("Error contract"),
]


def test_every_error_shape_is_identical(api: PaymentsApi, anon_http: ApiClient) -> None:
    wallet = api.funded_wallet("USDT", "1")
    cases = [
        anon_http.get("/v1/wallets"),  # 401
        api.wallets.get("wal_nope"),  # 404
        api.wallets.create("USDT"),  # 409
        api.payouts.create(wallet.id, "1", crypto_destination(), None),  # 400
        api.payouts.create(wallet.id, "999", crypto_destination(), idempotency_key()),  # 422 domain
        api.wallets.create("??"),  # 422 validation
        api.http.get("/v1/wallets", headers={"X-Sandbox-Scenario": "server_error"}),  # 500
    ]
    for response in cases:
        assert response.status >= 400
        assert_matches(response.json(), "error")
        assert response.error["request_id"] == response.headers["X-Request-Id"]


def test_unknown_routes_are_json_404s(anon_http: ApiClient) -> None:
    response = anon_http.get("/v1/does-not-exist")
    assert response.status == 404


def test_wrong_method_is_405(api: PaymentsApi) -> None:
    assert api.http.request("PUT", "/v1/wallets", json_body={}).status == 405


def test_invalid_json_body_is_a_422_not_a_500(api: PaymentsApi) -> None:
    raw = api.http._client.post(
        "/v1/wallets", content=b"{not json", headers={"Content-Type": "application/json"}
    )
    assert raw.status_code == 422
    assert raw.json()["error"]["code"] == "validation_error"
