from typing import Any

from payments_api.http import ApiClient, ApiResponse
from payments_api.models import Deposit


class DepositsClient:
    def __init__(self, http: ApiClient):
        self.http = http

    def create(
        self, wallet_id: str, amount: str, idempotency_key: str | None = None, **extra: Any
    ) -> ApiResponse:
        headers = {"Idempotency-Key": idempotency_key} if idempotency_key else None
        return self.http.post(
            "/v1/deposits", {"wallet_id": wallet_id, "amount": amount, **extra}, headers=headers
        )

    def create_ok(self, wallet_id: str, amount: str, **extra: Any) -> Deposit:
        return Deposit.model_validate(self.create(wallet_id, amount, **extra).assert_status(201).data)

    def get(self, deposit_id: str) -> ApiResponse:
        return self.http.get(f"/v1/deposits/{deposit_id}")

    def get_ok(self, deposit_id: str) -> Deposit:
        return Deposit.model_validate(self.get(deposit_id).assert_status(200).data)

    def list(self, **params: Any) -> ApiResponse:
        return self.http.get("/v1/deposits", params=params)
