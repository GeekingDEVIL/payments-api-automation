from decimal import Decimal

import allure
import pytest

from payments_api.clients import PaymentsApi
from payments_api.factories import bank_destination, crypto_destination, idempotency_key
from payments_api.models import Wallet

pytestmark = [pytest.mark.regression, allure.feature("Payouts"), allure.story("Lifecycle")]

FEE_PERCENT = Decimal("0.5")


def fee(amount: str) -> Decimal:
    return (Decimal(amount) * FEE_PERCENT / 100).quantize(Decimal("0.00000001"))


@pytest.mark.smoke
def test_crypto_payout_reserves_then_settles(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    with allure.step("Create payout: funds move from available to pending"):
        payout = api.payouts.create_ok(
            usdt_wallet.id, "200", crypto_destination("USDT"), idempotency_key(), reference="PAY-1"
        )
        assert payout.status == "processing"
        assert payout.fee == fee("200") == Decimal("1")
        assert payout.destination_type == "crypto"
        wallet = api.wallets.get_ok(usdt_wallet.id)
        assert (wallet.available_balance, wallet.pending_balance) == (Decimal("799"), Decimal("201"))
    with allure.step("Settle: pending is released, available unchanged"):
        completed = api.simulate.complete_payout_ok(payout.id, tx_hash="0xsettled")
        assert completed.status == "completed"
        assert completed.tx_hash == "0xsettled"
        assert completed.completed_at is not None
        wallet = api.wallets.get_ok(usdt_wallet.id)
        assert (wallet.available_balance, wallet.pending_balance) == (Decimal("799"), Decimal("0"))
    with allure.step("Ledger shows the debit including fee"):
        debit = next(e for e in api.transactions.list_ok(wallet_id=usdt_wallet.id) if e.type == "payout")
        assert debit.amount == Decimal("-201")
        assert debit.balance_after == Decimal("799")
        assert debit.reference_id == payout.id


def test_bank_payout_from_fiat_wallet(api: PaymentsApi, eur_wallet: Wallet) -> None:
    destination = bank_destination("DE")
    payout = api.payouts.create_ok(eur_wallet.id, "100", destination, idempotency_key())
    assert payout.destination_type == "bank"
    assert payout.destination["iban"] == destination["iban"]
    assert payout.destination["bank_country"] == "DE", "country must be derived from the IBAN when omitted"
    completed = api.simulate.complete_payout_ok(payout.id)
    assert completed.tx_hash is None, "bank payouts have no chain transaction"


def test_failed_payout_returns_funds_with_a_reversal_entry(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    payout = api.payouts.create_ok(usdt_wallet.id, "100", crypto_destination(), idempotency_key())
    failed = api.simulate.fail_payout(payout.id, reason="network_congested").assert_status(200).data
    assert failed["status"] == "failed"
    assert failed["failure_reason"] == "network_congested"
    wallet = api.wallets.get_ok(usdt_wallet.id)
    assert (wallet.available_balance, wallet.pending_balance) == (Decimal("1000"), Decimal("0"))
    reversal = api.transactions.list_ok(wallet_id=usdt_wallet.id, type="payout_reversal")
    assert len(reversal) == 1
    assert reversal[0].amount == Decimal("100.5")


def test_cancel_returns_funds_and_is_final(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    payout = api.payouts.create_ok(usdt_wallet.id, "50", crypto_destination(), idempotency_key())
    cancelled = api.payouts.cancel(payout.id).assert_status(200).data
    assert cancelled["status"] == "cancelled"
    assert api.wallets.get_ok(usdt_wallet.id).available_balance == Decimal("1000")
    api.payouts.cancel(payout.id).assert_error(409, "invalid_state")
    api.simulate.complete_payout(payout.id).assert_error(409, "invalid_state")
    api.simulate.fail_payout(payout.id).assert_error(409, "invalid_state")


def test_completed_payout_cannot_be_failed_or_cancelled(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    payout = api.payouts.create_ok(usdt_wallet.id, "10", crypto_destination(), idempotency_key())
    api.simulate.complete_payout_ok(payout.id)
    api.simulate.fail_payout(payout.id).assert_error(409, "invalid_state")
    api.payouts.cancel(payout.id).assert_error(409, "invalid_state")
    assert api.simulate.complete_payout_ok(payout.id).status == "completed", "completing twice is a no-op"


@pytest.mark.ledger
def test_exact_balance_can_be_paid_out_when_fee_is_covered(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    # 1000 available, fee 0.5%: the largest payable amount is 1000 / 1.005 = 995.02487562...
    payout = api.payouts.create_ok(usdt_wallet.id, "995.02", crypto_destination(), idempotency_key())
    wallet = api.wallets.get_ok(usdt_wallet.id)
    assert wallet.available_balance == Decimal("1000") - Decimal("995.02") - payout.fee
    assert wallet.available_balance >= 0


@pytest.mark.negative
def test_insufficient_funds_leaves_balances_untouched(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    response = api.payouts.create(
        usdt_wallet.id, "1000", crypto_destination(), idempotency_key()
    ).assert_error(422, "insufficient_funds")
    assert response.error["details"] == {"available_balance": "1000.00000000", "required": "1005.00000000"}
    wallet = api.wallets.get_ok(usdt_wallet.id)
    assert (wallet.available_balance, wallet.pending_balance) == (Decimal("1000"), Decimal("0"))
    assert api.payouts.list().assert_status(200).meta["total"] == 0, "a rejected payout must not be recorded"


def test_payout_list_filters(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    p1 = api.payouts.create_ok(usdt_wallet.id, "1", crypto_destination(), idempotency_key())
    api.payouts.create_ok(usdt_wallet.id, "2", crypto_destination(), idempotency_key())
    api.simulate.complete_payout_ok(p1.id)
    assert api.payouts.list(status="completed").assert_status(200).meta["total"] == 1
    assert api.payouts.list(status="processing").assert_status(200).meta["total"] == 1
    assert api.payouts.list(wallet_id=usdt_wallet.id).assert_status(200).meta["total"] == 2
    api.payouts.get("po_missing").assert_error(404, "not_found")
