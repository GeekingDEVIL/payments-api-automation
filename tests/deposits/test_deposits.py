from decimal import Decimal

import allure
import pytest

from payments_api.clients import PaymentsApi
from payments_api.factories import idempotency_key
from payments_api.schemas import assert_matches

pytestmark = [pytest.mark.regression, allure.feature("Deposits")]


@pytest.mark.smoke
def test_deposit_lifecycle_credits_the_wallet(api: PaymentsApi) -> None:
    wallet = api.wallets.create_ok("USDT")
    with allure.step("Create a pending deposit intent"):
        deposit = api.deposits.create_ok(wallet.id, "150.25", reference="INV-1", metadata={"order": 42})
        assert deposit.status == "pending"
        assert deposit.address.startswith("0x")
        assert len(deposit.address) == 42
        assert deposit.metadata == {"order": 42}
        assert api.wallets.get_ok(wallet.id).available_balance == Decimal("0"), (
            "pending deposits must not credit"
        )
    with allure.step("Confirm it on-chain"):
        confirmed = api.simulate.confirm_deposit_ok(deposit.id, tx_hash="0xabc123", confirmations=6)
        assert confirmed.status == "confirmed"
        assert confirmed.tx_hash == "0xabc123"
        assert confirmed.confirmations == 6
        assert confirmed.confirmed_at is not None
    with allure.step("Wallet and ledger agree"):
        assert api.wallets.get_ok(wallet.id).available_balance == Decimal("150.25")
        entries = api.transactions.list_ok(wallet_id=wallet.id)
        assert len(entries) == 1
        assert entries[0].type == "deposit"
        assert entries[0].amount == Decimal("150.25")
        assert entries[0].reference_id == deposit.id


@pytest.mark.parametrize(
    ("currency", "prefix", "length"),
    [("BTC", "bc1q", 42), ("ETH", "0x", 42), ("USDT", "0x", 42), ("EUR", "VA-", 19)],
)
def test_deposit_address_format_per_currency(
    api: PaymentsApi, currency: str, prefix: str, length: int
) -> None:
    wallet = api.wallets.create_ok(currency)
    deposit = api.deposits.create_ok(wallet.id, "1")
    assert deposit.address.startswith(prefix)
    assert len(deposit.address) == length


def test_confirming_twice_is_idempotent(api: PaymentsApi) -> None:
    wallet = api.wallets.create_ok("EUR")
    deposit = api.deposits.create_ok(wallet.id, "100")
    api.simulate.confirm_deposit_ok(deposit.id)
    api.simulate.confirm_deposit_ok(deposit.id)
    assert api.wallets.get_ok(wallet.id).available_balance == Decimal("100"), (
        "double confirmation must not double credit"
    )
    assert len(api.transactions.list_ok(wallet_id=wallet.id)) == 1


def test_failed_deposit_never_credits(api: PaymentsApi) -> None:
    wallet = api.wallets.create_ok("BTC")
    deposit = api.deposits.create_ok(wallet.id, "0.5")
    failed = api.simulate.fail_deposit(deposit.id, reason="chain_reorg").assert_status(200).data
    assert failed["status"] == "failed"
    assert failed["failure_reason"] == "chain_reorg"
    api.simulate.confirm_deposit(deposit.id).assert_error(409, "invalid_state")
    assert api.wallets.get_ok(wallet.id).available_balance == Decimal("0")


@pytest.mark.negative
@pytest.mark.parametrize(
    "amount",
    ["0", "-1", "abc", "", "1e3x", "0.000000001"],
    ids=["zero", "negative", "text", "empty", "garbage", "too-precise"],
)
def test_invalid_amounts_are_rejected(api: PaymentsApi, amount: str) -> None:
    wallet = api.wallets.create_ok("USDT")
    response = api.deposits.create(wallet.id, amount).assert_error(422, "validation_error")
    assert_matches(response.json(), "error")
    assert any(d["field"] == "amount" for d in response.error["details"])


@pytest.mark.negative
def test_deposit_to_unknown_wallet_is_404(api: PaymentsApi) -> None:
    api.deposits.create("wal_does_not_exist", "10").assert_error(404, "not_found")


def test_deposit_list_filters_by_status_and_wallet(api: PaymentsApi) -> None:
    usdt = api.wallets.create_ok("USDT")
    eur = api.wallets.create_ok("EUR")
    confirmed = api.deposits.create_ok(usdt.id, "10")
    api.simulate.confirm_deposit_ok(confirmed.id)
    api.deposits.create_ok(usdt.id, "20")
    api.deposits.create_ok(eur.id, "30")
    assert api.deposits.list().assert_status(200).meta["total"] == 3
    pending = api.deposits.list(status="pending").assert_status(200)
    assert pending.meta["total"] == 2
    assert all(d["status"] == "pending" for d in pending.data)
    usdt_only = api.deposits.list(wallet_id=usdt.id).assert_status(200)
    assert usdt_only.meta["total"] == 2
    assert all(d["currency"] == "USDT" for d in usdt_only.data)
    assert api.deposits.list(status="confirmed", wallet_id=eur.id).assert_status(200).meta["total"] == 0


@pytest.mark.idempotency
def test_deposit_creation_honours_optional_idempotency_key(api: PaymentsApi) -> None:
    wallet = api.wallets.create_ok("USDT")
    key = idempotency_key("dep")
    first = api.deposits.create(wallet.id, "7", idempotency_key=key).assert_status(201)
    replay = api.deposits.create(wallet.id, "7", idempotency_key=key).assert_status(201)
    assert replay.headers.get("Idempotent-Replayed") == "true"
    assert replay.json() == first.json()
    assert api.deposits.list().assert_status(200).meta["total"] == 1
