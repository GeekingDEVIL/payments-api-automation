import builtins
from typing import Any

from payments_api.http import ApiClient, ApiResponse
from payments_api.models import WebhookDelivery, WebhookEndpoint


class WebhooksClient:
    def __init__(self, http: ApiClient):
        self.http = http

    def register(
        self, url: str, events: list[str] | None = None, description: str | None = None
    ) -> ApiResponse:
        body: dict[str, Any] = {"url": url, "events": events or ["*"]}
        if description:
            body["description"] = description
        return self.http.post("/v1/webhooks", body)

    def register_ok(self, url: str, events: list[str] | None = None) -> WebhookEndpoint:
        return WebhookEndpoint.model_validate(self.register(url, events).assert_status(201).data)

    def list(self) -> ApiResponse:
        return self.http.get("/v1/webhooks")

    def get(self, endpoint_id: str) -> ApiResponse:
        return self.http.get(f"/v1/webhooks/{endpoint_id}")

    def delete(self, endpoint_id: str) -> ApiResponse:
        return self.http.delete(f"/v1/webhooks/{endpoint_id}")

    def send_test(self, endpoint_id: str) -> ApiResponse:
        return self.http.post(f"/v1/webhooks/{endpoint_id}/test")

    def deliveries(self, endpoint_id: str) -> builtins.list[WebhookDelivery]:
        response = self.http.get(f"/v1/webhooks/{endpoint_id}/deliveries").assert_status(200)
        return [WebhookDelivery.model_validate(d) for d in response.data]

    def retry(self, delivery_id: str) -> ApiResponse:
        return self.http.post(f"/v1/webhook-deliveries/{delivery_id}/retry")

    def events(self) -> ApiResponse:
        return self.http.get("/v1/webhook-events")

    def event_types(self) -> ApiResponse:
        return self.http.get("/v1/webhook-event-types")
