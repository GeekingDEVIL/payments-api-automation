import allure
import pytest

from payments_api.clients import AdminClient, PaymentsApi
from payments_api.config import Settings
from payments_api.factories import merchant_payload
from payments_api.http import ApiClient
from payments_api.schemas import assert_matches

pytestmark = [
    pytest.mark.auth,
    pytest.mark.regression,
    allure.feature("Security"),
    allure.story("Authentication"),
]


@pytest.mark.smoke
def test_merchant_can_read_own_identity(api: PaymentsApi) -> None:
    body = api.me().assert_status(200).data
    assert api.merchant is not None
    assert body["id"] == api.merchant.id
    assert "api_key" not in body, "the API key must never be echoed back"


@pytest.mark.negative
@pytest.mark.parametrize(
    ("headers", "expected_message"),
    [
        ({}, "Missing X-API-Key header"),
        ({"X-API-Key": "sk_test_definitely_not_a_key"}, "Invalid API key"),
        ({"X-API-Key": ""}, "Missing X-API-Key header"),
    ],
    ids=["missing", "invalid", "empty"],
)
def test_merchant_endpoints_reject_bad_credentials(
    anon_http: ApiClient, headers: dict[str, str], expected_message: str
) -> None:
    response = anon_http.get("/v1/wallets", headers=headers).assert_error(401, "unauthorized")
    assert response.error["message"] == expected_message
    assert_matches(response.json(), "error")


@pytest.mark.negative
def test_admin_endpoints_reject_merchant_keys(anon_http: ApiClient, api: PaymentsApi) -> None:
    payload = merchant_payload()
    anon_http.post("/v1/admin/merchants", payload).assert_error(401, "unauthorized")
    anon_http.post("/v1/admin/merchants", payload, headers={"X-Admin-Key": api.api_key}).assert_error(
        401, "unauthorized"
    )


def test_admin_key_is_not_a_merchant_key(anon_http: ApiClient, settings: Settings) -> None:
    anon_http.get("/v1/wallets", headers={"X-API-Key": settings.api_admin_key}).assert_error(
        401, "unauthorized"
    )


def test_rotating_a_key_invalidates_the_old_one(
    anon_http: ApiClient, admin: AdminClient, api: PaymentsApi
) -> None:
    assert api.merchant is not None
    rotated = admin.rotate_key(api.merchant.id).assert_status(200).data
    assert rotated["api_key"] != api.api_key
    api.me().assert_error(401, "unauthorized")
    fresh = PaymentsApi(anon_http, rotated["api_key"])
    assert fresh.me().assert_status(200).data["id"] == api.merchant.id


def test_rate_limit_headers_are_present_and_decrement(api: PaymentsApi) -> None:
    first = api.me().assert_status(200)
    second = api.me().assert_status(200)
    limit = int(first.headers["X-RateLimit-Limit"])
    assert limit > 0
    assert int(second.headers["X-RateLimit-Remaining"]) == int(first.headers["X-RateLimit-Remaining"]) - 1


def test_duplicate_merchant_email_is_a_conflict(admin: AdminClient) -> None:
    payload = merchant_payload()
    admin.create_merchant(**payload).assert_status(201)
    admin.create_merchant(**payload).assert_error(409, "merchant_exists")


@pytest.mark.negative
def test_merchant_creation_validation(admin: AdminClient) -> None:
    response = admin.create_merchant(name="A", email="not-an-email").assert_error(422, "validation_error")
    fields = {d["field"] for d in response.error["details"]}
    assert fields == {"name", "email"}
