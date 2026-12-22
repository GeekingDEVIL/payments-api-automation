from decimal import Decimal

from payments_api.clients.deposits import DepositsClient
from payments_api.clients.payouts import PayoutsClient
from payments_api.clients.simulate import SimulateClient
from payments_api.clients.transactions import TransactionsClient
from payments_api.clients.wallets import WalletsClient
from payments_api.clients.webhooks import WebhooksClient
from payments_api.http import ApiClient, ApiResponse
from payments_api.models import Merchant, Wallet


class PaymentsApi:
    """Everything a merchant can do, behind one API key."""

    def __init__(self, http: ApiClient, api_key: str, merchant: Merchant | None = None):
        self.http = http.with_headers(**{"X-API-Key": api_key})
        self.api_key = api_key
        self.merchant = merchant
        self.wallets = WalletsClient(self.http)
        self.deposits = DepositsClient(self.http)
        self.payouts = PayoutsClient(self.http)
        self.transactions = TransactionsClient(self.http)
        self.webhooks = WebhooksClient(self.http)
        self.simulate = SimulateClient(self.http)

    def me(self) -> ApiResponse:
        return self.http.get("/v1/me")

    def funded_wallet(self, currency: str, amount: str) -> Wallet:
        """Create a wallet and credit it through a confirmed deposit. The workhorse of payout tests."""
        wallet = self.wallets.create_ok(currency)
        deposit = self.deposits.create_ok(wallet.id, amount, reference="test-funding")
        self.simulate.confirm_deposit_ok(deposit.id)
        funded = self.wallets.get_ok(wallet.id)
        assert funded.available_balance == Decimal(amount), f"funding failed: {funded}"
        return funded

    def close(self) -> None:
        self.http.close()
