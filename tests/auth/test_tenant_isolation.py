import allure
import pytest

from payments_api.clients import PaymentsApi
from payments_api.factories import crypto_destination, idempotency_key

pytestmark = [
    pytest.mark.auth,
    pytest.mark.regression,
    allure.feature("Security"),
    allure.story("Tenant isolation"),
]


def test_wallets_are_invisible_to_other_merchants(api: PaymentsApi, other_api: PaymentsApi) -> None:
    wallet = api.wallets.create_ok("USDT")
    other_api.wallets.get(wallet.id).assert_error(404, "not_found")
    assert other_api.wallets.list().assert_status(200).meta["total"] == 0


def test_payouts_and_deposits_are_scoped(api: PaymentsApi, other_api: PaymentsApi, usdt_wallet) -> None:
    payout = api.payouts.create_ok(usdt_wallet.id, "10", crypto_destination(), idempotency_key())
    deposit = api.deposits.create_ok(usdt_wallet.id, "5")
    other_api.payouts.get(payout.id).assert_error(404, "not_found")
    other_api.deposits.get(deposit.id).assert_error(404, "not_found")
    other_api.simulate.complete_payout(payout.id).assert_error(404, "not_found")
    other_api.simulate.confirm_deposit(deposit.id).assert_error(404, "not_found")


def test_another_merchant_cannot_pay_out_from_my_wallet(
    api: PaymentsApi, other_api: PaymentsApi, usdt_wallet
) -> None:
    other_api.payouts.create(usdt_wallet.id, "10", crypto_destination(), idempotency_key()).assert_error(
        404, "not_found"
    )
    assert api.wallets.get_ok(usdt_wallet.id).available_balance == 1000


def test_webhook_endpoints_and_deliveries_are_scoped(api: PaymentsApi, other_api: PaymentsApi) -> None:
    endpoint = api.webhooks.register_ok("https://merchant-a.example/hooks")
    other_api.webhooks.get(endpoint.id).assert_error(404, "not_found")
    other_api.webhooks.delete(endpoint.id).assert_error(404, "not_found")
    other_api.webhooks.send_test(endpoint.id).assert_error(404, "not_found")
