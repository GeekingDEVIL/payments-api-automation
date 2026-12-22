from payments_api.http import ApiClient, ApiResponse
from payments_api.models import Wallet


class WalletsClient:
    def __init__(self, http: ApiClient):
        self.http = http

    def create(self, currency: str) -> ApiResponse:
        return self.http.post("/v1/wallets", {"currency": currency})

    def create_ok(self, currency: str) -> Wallet:
        return Wallet.model_validate(self.create(currency).assert_status(201).data)

    def get(self, wallet_id: str) -> ApiResponse:
        return self.http.get(f"/v1/wallets/{wallet_id}")

    def get_ok(self, wallet_id: str) -> Wallet:
        return Wallet.model_validate(self.get(wallet_id).assert_status(200).data)

    def list(self, **params: int) -> ApiResponse:
        return self.http.get("/v1/wallets", params=params)
