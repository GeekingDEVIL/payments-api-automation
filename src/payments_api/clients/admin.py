from payments_api.http import ApiClient, ApiResponse
from payments_api.models import Merchant


class AdminClient:
    def __init__(self, http: ApiClient, admin_key: str):
        self.http = http.with_headers(**{"X-Admin-Key": admin_key})

    def create_merchant(self, name: str, email: str) -> ApiResponse:
        return self.http.post("/v1/admin/merchants", {"name": name, "email": email})

    def create_merchant_ok(self, name: str, email: str) -> Merchant:
        return Merchant.model_validate(self.create_merchant(name, email).assert_status(201).data)

    def list_merchants(self, **params: int) -> ApiResponse:
        return self.http.get("/v1/admin/merchants", params=params)

    def rotate_key(self, merchant_id: str) -> ApiResponse:
        return self.http.post(f"/v1/admin/merchants/{merchant_id}/rotate-key")
