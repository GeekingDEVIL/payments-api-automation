import allure
import pytest

from payments_api.clients import PaymentsApi
from payments_api.factories import bank_destination, crypto_destination, eth_address, iban, idempotency_key
from payments_api.models import Wallet
from payments_api.schemas import assert_matches

pytestmark = [
    pytest.mark.regression,
    pytest.mark.negative,
    allure.feature("Payouts"),
    allure.story("Destination validation"),
]


@pytest.mark.parametrize("country", ["DE", "GB", "NL", "FR"])
def test_valid_ibans_from_several_countries_are_accepted(
    api: PaymentsApi, eur_wallet: Wallet, country: str
) -> None:
    destination = bank_destination(country)
    payout = api.payouts.create_ok(eur_wallet.id, "1", destination, idempotency_key())
    assert payout.destination["bank_country"] == country


def test_iban_is_normalised_spaces_and_case(api: PaymentsApi, eur_wallet: Wallet) -> None:
    clean = iban("DE")
    spaced = " ".join(clean[i : i + 4] for i in range(0, len(clean), 4)).lower()
    destination = {**bank_destination("DE"), "iban": spaced}
    payout = api.payouts.create_ok(eur_wallet.id, "1", destination, idempotency_key())
    assert payout.destination["iban"] == clean


def corrupt_checksum(value: str) -> str:
    """Change the last digit so the mod-97 check fails while the shape stays valid."""
    return value[:-1] + str((int(value[-1]) + 1) % 10)


@pytest.mark.parametrize(
    ("make_iban", "expected_code"),
    [
        (lambda: corrupt_checksum(iban("DE")), "invalid_iban"),
        (lambda: iban("DE")[:-2], "invalid_iban"),  # wrong length for DE
        (lambda: "XX00INVALID000000", "invalid_iban"),  # unknown country, bad checksum
        (lambda: "DE89 3704 0044 0532 0130 0", "invalid_iban"),  # truncated
        (lambda: "1234", "validation_error"),  # too short to even be an IBAN
    ],
    ids=["bad-checksum", "wrong-length", "unknown-country", "truncated", "too-short"],
)
def test_invalid_ibans_are_rejected(
    api: PaymentsApi, eur_wallet: Wallet, make_iban, expected_code: str
) -> None:
    destination = {**bank_destination("DE"), "iban": make_iban()}
    response = api.payouts.create(eur_wallet.id, "1", destination, idempotency_key()).assert_error(
        422, expected_code
    )
    assert_matches(response.json(), "error")


@pytest.mark.parametrize(
    "bad_bic",
    ["DEUT", "DEUTDEFFXXXXX", "12345678", "DEUT1EFF", "deutdeff-"],
    ids=["short", "long", "digits", "digit-in-country", "symbol"],
)
def test_invalid_bics_are_rejected(api: PaymentsApi, eur_wallet: Wallet, bad_bic: str) -> None:
    destination = {**bank_destination("DE"), "bic": bad_bic}
    response = api.payouts.create(eur_wallet.id, "1", destination, idempotency_key())
    assert response.status == 422
    assert response.error["code"] in {"invalid_bic", "validation_error"}


def test_bic_is_upper_cased(api: PaymentsApi, eur_wallet: Wallet) -> None:
    destination = {**bank_destination("DE"), "bic": "deutdeff"}
    payout = api.payouts.create_ok(eur_wallet.id, "1", destination, idempotency_key())
    assert payout.destination["bic"] == "DEUTDEFF"


@pytest.mark.parametrize(
    ("currency", "address"),
    [
        ("USDT", "0x123456789012345678901234"),  # too short
        ("ETH", "0xZZZZ35Cc6634C0532925a3b844Bc454e4438f44e"),  # non-hex
        ("BTC", "0x742d35Cc6634C0532925a3b844Bc454e4438f44e"),  # eth address for btc
    ],
    ids=["short", "non-hex", "wrong-chain"],
)
def test_invalid_crypto_addresses_are_rejected(api: PaymentsApi, currency: str, address: str) -> None:
    wallet = api.funded_wallet(currency, "10")
    destination = {"type": "crypto", "address": address}
    api.payouts.create(wallet.id, "1", destination, idempotency_key()).assert_error(
        422, "invalid_crypto_address"
    )


def test_fiat_wallet_cannot_pay_to_a_crypto_address(api: PaymentsApi, eur_wallet: Wallet) -> None:
    api.payouts.create(eur_wallet.id, "1", crypto_destination("ETH"), idempotency_key()).assert_error(
        422, "destination_currency_mismatch"
    )


def test_crypto_wallet_can_pay_to_a_bank_account(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    # Off-ramp: stablecoin balance settled to a bank account is a supported flow.
    api.payouts.create_ok(usdt_wallet.id, "1", bank_destination("GB"), idempotency_key())


@pytest.mark.parametrize(
    ("body_patch", "field"),
    [
        ({"destination": {"type": "paypal", "email": "x@example.com"}}, "destination"),
        ({"destination": {"type": "crypto"}}, "destination.crypto.address"),
        ({"destination": {"type": "bank", "iban": iban("DE")}}, "destination.bank.account_holder"),
        ({"amount": "-5"}, "amount"),
        ({"reference": "x" * 121}, "reference"),
    ],
    ids=[
        "unknown-destination-type",
        "missing-address",
        "missing-holder",
        "negative-amount",
        "reference-too-long",
    ],
)
def test_schema_violations_name_the_field(
    api: PaymentsApi, usdt_wallet: Wallet, body_patch: dict, field: str
) -> None:
    body = {"wallet_id": usdt_wallet.id, "amount": "1", "destination": crypto_destination(), **body_patch}
    response = api.http.post(
        "/v1/payouts", body, headers={"Idempotency-Key": idempotency_key()}
    ).assert_error(422, "validation_error")
    fields = {d["field"] for d in response.error["details"]}
    assert any(f.startswith(field) for f in fields), f"expected a detail for '{field}', got {fields}"


def test_eth_address_checksum_case_is_preserved(api: PaymentsApi, usdt_wallet: Wallet) -> None:
    address = eth_address()
    payout = api.payouts.create_ok(
        usdt_wallet.id, "1", {"type": "crypto", "address": address}, idempotency_key()
    )
    assert payout.destination["address"] == address
