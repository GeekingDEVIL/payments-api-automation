import csv
import io
from decimal import Decimal

import allure
import pytest

from payments_api.clients import PaymentsApi
from payments_api.factories import crypto_destination, idempotency_key
from payments_api.models import Wallet

pytestmark = [pytest.mark.ledger, pytest.mark.regression, allure.feature("Ledger")]


def test_ledger_is_a_running_balance(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    p1 = api.payouts.create_ok(usdt_wallet.id, "100", crypto_destination(), idempotency_key())
    api.payouts.create_ok(usdt_wallet.id, "50", crypto_destination(), idempotency_key())
    api.simulate.fail_payout(p1.id).assert_status(200)
    entries = sorted(api.transactions.list_ok(wallet_id=usdt_wallet.id), key=lambda e: e.created_at)
    assert [e.type for e in entries] == ["deposit", "payout", "payout", "payout_reversal"]
    running = Decimal("0")
    for entry in entries:
        running += entry.amount
        assert entry.balance_after == running, (
            f"{entry.type}: balance_after {entry.balance_after} != running {running}"
        )
    assert api.wallets.get_ok(usdt_wallet.id).available_balance == running


def test_sum_of_ledger_equals_available_balance_across_wallets(api: PaymentsApi) -> None:
    for currency, funding in (("USDT", "300"), ("EUR", "120.5"), ("BTC", "0.25")):
        api.funded_wallet(currency, funding)
    for wallet in api.wallets.list().assert_status(200).data:
        total = sum((e.amount for e in api.transactions.list_ok(wallet_id=wallet["id"])), Decimal("0"))
        assert total == Decimal(wallet["available_balance"]), wallet["currency"]


def test_transactions_can_be_filtered_by_type_and_wallet(
    api: PaymentsApi, usdt_wallet: Wallet, eur_wallet: Wallet
) -> None:
    api.payouts.create_ok(usdt_wallet.id, "10", crypto_destination(), idempotency_key())
    assert api.transactions.list().assert_status(200).meta["total"] == 3
    assert api.transactions.list(type="deposit").assert_status(200).meta["total"] == 2
    assert api.transactions.list(wallet_id=eur_wallet.id).assert_status(200).meta["total"] == 1
    assert api.transactions.list(type="payout", wallet_id=eur_wallet.id).assert_status(200).meta["total"] == 0


def test_transactions_are_newest_first(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    api.payouts.create_ok(usdt_wallet.id, "1", crypto_destination(), idempotency_key())
    entries = api.transactions.list_ok(wallet_id=usdt_wallet.id)
    assert [e.type for e in entries] == ["payout", "deposit"]
    assert entries[0].created_at >= entries[1].created_at


def test_csv_report_matches_the_ledger(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    api.payouts.create_ok(usdt_wallet.id, "100", crypto_destination(), idempotency_key())
    response = api.transactions.csv_report(wallet_id=usdt_wallet.id).assert_status(200)
    assert response.headers["content-type"].startswith("text/csv")
    assert "attachment" in response.headers["content-disposition"]
    allure.attach(response.text, name="transactions.csv", attachment_type=allure.attachment_type.CSV)
    rows = list(csv.DictReader(io.StringIO(response.text)))
    expected = {e.id: e for e in api.transactions.list_ok(wallet_id=usdt_wallet.id)}
    assert {r["id"] for r in rows} == set(expected)
    for row in rows:
        entry = expected[row["id"]]
        assert Decimal(row["amount"]) == entry.amount
        assert Decimal(row["balance_after"]) == entry.balance_after
        assert row["currency"] == entry.currency == "USDT"
    assert [r["type"] for r in rows] == ["deposit", "payout"], "CSV is chronological"


def test_csv_for_an_empty_wallet_has_only_a_header(api: PaymentsApi) -> None:
    wallet = api.wallets.create_ok("GBP")
    text = api.transactions.csv_report(wallet_id=wallet.id).assert_status(200).text
    lines = [line for line in text.splitlines() if line.strip()]
    assert len(lines) == 1
    assert lines[0].split(",")[:3] == ["id", "created_at", "wallet_id"]
