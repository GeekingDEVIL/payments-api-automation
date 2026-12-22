import allure
import pytest

from payments_api.http import ApiClient

pytestmark = [pytest.mark.smoke, allure.feature("Platform"), allure.story("Health")]


def test_health_reports_ok_and_version(anon_http: ApiClient) -> None:
    body = anon_http.get("/health").assert_status(200).json()
    assert body["status"] == "ok"
    assert body["version"].count(".") == 2, "semver expected"


def test_ready_checks_the_database(anon_http: ApiClient) -> None:
    body = anon_http.get("/ready").assert_status(200).json()
    assert body["status"] == "ready"
    assert body["database"] in {"sqlite", "postgresql+psycopg", "postgresql"}


def test_every_response_carries_a_request_id(anon_http: ApiClient) -> None:
    response = anon_http.get("/health").assert_status(200)
    assert response.headers["X-Request-Id"].startswith("req_")
    echoed = anon_http.get("/health", headers={"X-Request-Id": "trace-qa-123"})
    assert echoed.headers["X-Request-Id"] == "trace-qa-123", "client-supplied request id should be echoed"


def test_openapi_document_is_served(anon_http: ApiClient) -> None:
    spec = anon_http.get("/openapi.json").assert_status(200).json()
    assert spec["openapi"].startswith("3.")
    assert "/v1/payouts" in spec["paths"]
