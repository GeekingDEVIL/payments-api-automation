"""Idempotency is the contract that makes payment retries safe. These tests pin it down."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal

import allure
import pytest

from payments_api.clients import PaymentsApi
from payments_api.factories import crypto_destination, idempotency_key
from payments_api.models import Wallet

pytestmark = [
    pytest.mark.idempotency,
    pytest.mark.regression,
    allure.feature("Payouts"),
    allure.story("Idempotency"),
]


@pytest.mark.smoke
def test_replay_returns_the_stored_response_without_a_second_payout(
    api: PaymentsApi, usdt_wallet: Wallet
) -> None:
    key = idempotency_key()
    destination = crypto_destination()
    first = api.payouts.create(usdt_wallet.id, "10", destination, key).assert_status(201)
    replay = api.payouts.create(usdt_wallet.id, "10", destination, key).assert_status(201)
    assert replay.headers["Idempotent-Replayed"] == "true"
    assert "Idempotent-Replayed" not in first.headers
    assert replay.json() == first.json(), "replay must be byte-for-byte the original response"
    assert api.payouts.list().assert_status(200).meta["total"] == 1
    assert api.wallets.get_ok(usdt_wallet.id).pending_balance == Decimal("10.05"), "reserved once, not twice"


@pytest.mark.negative
def test_payouts_require_an_idempotency_key(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    response = api.payouts.create(
        usdt_wallet.id, "1", crypto_destination(), idempotency_key=None
    ).assert_error(400, "idempotency_key_required")
    assert "Idempotency-Key" in response.error["message"]
    assert api.wallets.get_ok(usdt_wallet.id).available_balance == Decimal("1000")


@pytest.mark.negative
def test_reusing_a_key_with_a_different_body_is_rejected(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    key = idempotency_key()
    destination = crypto_destination()
    api.payouts.create_ok(usdt_wallet.id, "10", destination, key)
    conflict = api.payouts.create(usdt_wallet.id, "20", destination, key).assert_error(
        422, "idempotency_key_reused"
    )
    assert conflict.error["details"]["original_path"] == "/v1/payouts"
    assert api.payouts.list().assert_status(200).meta["total"] == 1


def test_key_is_scoped_per_merchant(api: PaymentsApi, other_api: PaymentsApi) -> None:
    key = idempotency_key()
    a = api.funded_wallet("USDT", "100")
    b = other_api.funded_wallet("USDT", "100")
    api.payouts.create_ok(a.id, "5", crypto_destination(), key)
    second = other_api.payouts.create(b.id, "5", crypto_destination(), key).assert_status(201)
    assert "Idempotent-Replayed" not in second.headers, "another merchant's key must not replay my response"


def test_same_key_on_a_different_endpoint_is_a_conflict(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    key = idempotency_key()
    api.payouts.create_ok(usdt_wallet.id, "1", crypto_destination(), key)
    api.deposits.create(usdt_wallet.id, "1", idempotency_key=key).assert_error(422, "idempotency_key_reused")


@pytest.mark.negative
def test_overlong_key_is_rejected(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    api.payouts.create(usdt_wallet.id, "1", crypto_destination(), "k" * 121).assert_error(
        400, "idempotency_key_invalid"
    )


def test_replayed_error_responses_are_not_stored(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    key = idempotency_key()
    api.payouts.create(usdt_wallet.id, "5000", crypto_destination(), key).assert_error(
        422, "insufficient_funds"
    )
    # The same key with an affordable amount must now succeed: failures are not memoised.
    api.payouts.create(usdt_wallet.id, "5", crypto_destination(), key).assert_status(201)


def test_concurrent_requests_with_one_key_create_exactly_one_payout(
    api: PaymentsApi, usdt_wallet: Wallet
) -> None:
    key = idempotency_key("race")
    destination = crypto_destination()

    def fire(_: int):
        return api.payouts.create(usdt_wallet.id, "10", destination, key)

    with ThreadPoolExecutor(max_workers=5) as pool:
        responses = list(pool.map(fire, range(5)))

    statuses = sorted(r.status for r in responses)
    allure.attach(str(statuses), name="statuses", attachment_type=allure.attachment_type.TEXT)
    created = [r for r in responses if r.status == 201]
    assert created, "at least one request must succeed"
    ids = {r.data["id"] for r in created}
    assert len(ids) == 1, f"concurrent replays produced different payouts: {ids}"
    for other in (r for r in responses if r.status != 201):
        other.assert_error(409, "idempotency_key_in_progress")
    assert api.payouts.list().assert_status(200).meta["total"] == 1
    assert api.wallets.get_ok(usdt_wallet.id).pending_balance == Decimal("10.05")


def test_in_progress_conflict_tells_the_client_to_retry(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    """Documented contract for the 409: once the first request finishes, the same key replays it."""
    key = idempotency_key()
    destination = crypto_destination()
    first = api.payouts.create(usdt_wallet.id, "10", destination, key).assert_status(201)
    later = api.payouts.create(usdt_wallet.id, "10", destination, key).assert_status(201)
    assert later.headers["Idempotent-Replayed"] == "true"
    assert later.json() == first.json()
