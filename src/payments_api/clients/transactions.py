import builtins
from typing import Any

from payments_api.http import ApiClient, ApiResponse
from payments_api.models import LedgerEntry


class TransactionsClient:
    def __init__(self, http: ApiClient):
        self.http = http

    def list(self, **params: Any) -> ApiResponse:
        return self.http.get("/v1/transactions", params=params)

    def list_ok(self, **params: Any) -> builtins.list[LedgerEntry]:
        return [LedgerEntry.model_validate(e) for e in self.list(**params).assert_status(200).data]

    def csv_report(self, **params: Any) -> ApiResponse:
        return self.http.get("/v1/reports/transactions.csv", params=params)
