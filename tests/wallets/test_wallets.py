from decimal import Decimal

import allure
import pytest

from payments_api.clients import PaymentsApi
from payments_api.factories import CURRENCIES
from payments_api.models import Wallet
from payments_api.schemas import assert_matches

pytestmark = [pytest.mark.regression, allure.feature("Wallets")]


@pytest.mark.smoke
def test_create_wallet_starts_empty(api: PaymentsApi) -> None:
    wallet = api.wallets.create_ok("USDT")
    assert wallet.currency == "USDT"
    assert wallet.available_balance == Decimal("0")
    assert wallet.pending_balance == Decimal("0")
    assert wallet.id.startswith("wal_")


@pytest.mark.parametrize("currency", CURRENCIES)
def test_every_supported_currency_can_have_a_wallet(api: PaymentsApi, currency: str) -> None:
    assert api.wallets.create_ok(currency).currency == currency


def test_currency_is_case_insensitive_and_normalised(api: PaymentsApi) -> None:
    assert api.wallets.create_ok("usdc").currency == "USDC"


def test_one_wallet_per_currency(api: PaymentsApi) -> None:
    first = api.wallets.create_ok("EUR")
    conflict = api.wallets.create("EUR").assert_error(409, "wallet_exists")
    assert conflict.error["details"]["wallet_id"] == first.id


@pytest.mark.negative
@pytest.mark.parametrize("currency", ["DOGE", "", "US", "usd t", "€"])
def test_unsupported_currency_is_rejected(api: PaymentsApi, currency: str) -> None:
    response = api.wallets.create(currency).assert_error(422, "validation_error")
    assert_matches(response.json(), "error")
    assert response.error["details"][0]["field"] == "currency"


def test_money_is_serialised_as_strings_not_floats(api: PaymentsApi) -> None:
    wallet = api.funded_wallet("BTC", "0.12345678")
    raw = api.wallets.get(wallet.id).assert_status(200).data
    assert isinstance(raw["available_balance"], str), "amounts must be strings to avoid float precision loss"
    assert Decimal(raw["available_balance"]) == Decimal("0.12345678")


def test_wallet_list_is_paginated(api: PaymentsApi) -> None:
    for currency in ("USDT", "EUR", "BTC", "GBP", "INR"):
        api.wallets.create_ok(currency)
    page1 = api.wallets.list(limit=2, offset=0).assert_status(200)
    assert_matches(page1.json(), "page")
    assert page1.meta == {"limit": 2, "offset": 0, "total": 5, "has_more": True}
    page3 = api.wallets.list(limit=2, offset=4).assert_status(200)
    assert len(page3.data) == 1
    assert page3.meta["has_more"] is False
    all_ids = {w["id"] for p in (page1, api.wallets.list(limit=2, offset=2), page3) for w in p.data}
    assert len(all_ids) == 5, "pages must not overlap or skip"


@pytest.mark.negative
@pytest.mark.parametrize(("limit", "offset"), [(0, 0), (201, 0), (10, -1), ("abc", 0)])
def test_pagination_bounds_are_validated(api: PaymentsApi, limit, offset) -> None:
    api.wallets.list(limit=limit, offset=offset).assert_error(422, "validation_error")


def test_unknown_wallet_is_404(api: PaymentsApi) -> None:
    response = api.wallets.get("wal_000000000000000000000000").assert_error(404, "not_found")
    assert "wal_000000000000000000000000" in response.error["message"]


def test_wallet_response_parses_strictly(api: PaymentsApi) -> None:
    raw = api.wallets.create("INR").assert_status(201).data
    Wallet.model_validate(raw)  # extra or missing fields raise
