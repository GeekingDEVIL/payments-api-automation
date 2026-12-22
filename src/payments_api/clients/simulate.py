from payments_api.http import ApiClient, ApiResponse
from payments_api.models import Deposit, Payout


class SimulateClient:
    """Drives the sandbox's stand-ins for the blockchain and the bank."""

    def __init__(self, http: ApiClient):
        self.http = http

    def confirm_deposit(
        self, deposit_id: str, tx_hash: str | None = None, confirmations: int = 12
    ) -> ApiResponse:
        body = {"confirmations": confirmations, **({"tx_hash": tx_hash} if tx_hash else {})}
        return self.http.post(f"/v1/simulate/deposits/{deposit_id}/confirm", body)

    def confirm_deposit_ok(self, deposit_id: str, **kw: str | int) -> Deposit:
        return Deposit.model_validate(self.confirm_deposit(deposit_id, **kw).assert_status(200).data)  # type: ignore[arg-type]

    def fail_deposit(self, deposit_id: str, reason: str = "simulated_failure") -> ApiResponse:
        return self.http.post(f"/v1/simulate/deposits/{deposit_id}/fail", {"reason": reason})

    def complete_payout(self, payout_id: str, tx_hash: str | None = None) -> ApiResponse:
        return self.http.post(
            f"/v1/simulate/payouts/{payout_id}/complete", {"tx_hash": tx_hash} if tx_hash else {}
        )

    def complete_payout_ok(self, payout_id: str, tx_hash: str | None = None) -> Payout:
        return Payout.model_validate(self.complete_payout(payout_id, tx_hash).assert_status(200).data)

    def fail_payout(self, payout_id: str, reason: str = "simulated_failure") -> ApiResponse:
        return self.http.post(f"/v1/simulate/payouts/{payout_id}/fail", {"reason": reason})
