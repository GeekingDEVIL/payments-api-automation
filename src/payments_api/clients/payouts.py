from typing import Any

from payments_api.http import ApiClient, ApiResponse
from payments_api.models import Payout


class PayoutsClient:
    def __init__(self, http: ApiClient):
        self.http = http

    def create(
        self,
        wallet_id: str,
        amount: str,
        destination: dict[str, Any],
        idempotency_key: str | None,
        **extra: Any,
    ) -> ApiResponse:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        body = {"wallet_id": wallet_id, "amount": amount, "destination": destination, **extra}
        return self.http.post("/v1/payouts", body, headers=headers)

    def create_ok(
        self, wallet_id: str, amount: str, destination: dict[str, Any], idempotency_key: str, **extra: Any
    ) -> Payout:
        return Payout.model_validate(
            self.create(wallet_id, amount, destination, idempotency_key, **extra).assert_status(201).data
        )

    def get(self, payout_id: str) -> ApiResponse:
        return self.http.get(f"/v1/payouts/{payout_id}")

    def get_ok(self, payout_id: str) -> Payout:
        return Payout.model_validate(self.get(payout_id).assert_status(200).data)

    def list(self, **params: Any) -> ApiResponse:
        return self.http.get("/v1/payouts", params=params)

    def cancel(self, payout_id: str) -> ApiResponse:
        return self.http.post(f"/v1/payouts/{payout_id}/cancel")
