"""Test data. Everything here is valid by construction so a test can state exactly what it breaks."""

import random
import secrets
import string
from decimal import Decimal

from faker import Faker

fake = Faker()

CURRENCIES = ("USDT", "USDC", "BTC", "ETH", "USD", "EUR", "GBP", "INR")
CRYPTO = ("USDT", "USDC", "BTC", "ETH")
FIAT = ("USD", "EUR", "GBP", "INR")

_IBAN_BBAN_LENGTH = {"DE": 18, "GB": 18, "NL": 14, "FR": 23}


def unique_suffix() -> str:
    return secrets.token_hex(4)


def merchant_payload() -> dict[str, str]:
    suffix = unique_suffix()
    return {"name": f"{fake.company()} {suffix}", "email": f"qa-{suffix}@example.com"}


def _iban_checksum(country: str, bban: str) -> str:
    rearranged = bban + country + "00"
    numeric = "".join(str(int(ch, 36)) for ch in rearranged)
    return f"{98 - int(numeric) % 97:02d}"


def iban(country: str = "DE") -> str:
    """A random IBAN with a valid ISO 13616 mod-97 checksum."""
    length = _IBAN_BBAN_LENGTH[country]
    if country == "GB":
        bban = "".join(random.choices(string.ascii_uppercase, k=4)) + "".join(
            random.choices(string.digits, k=14)
        )
    elif country == "NL":
        bban = "".join(random.choices(string.ascii_uppercase, k=4)) + "".join(
            random.choices(string.digits, k=10)
        )
    else:
        bban = "".join(random.choices(string.digits, k=length))
    return f"{country}{_iban_checksum(country, bban)}{bban}"


def bic(country: str = "DE") -> str:
    return "".join(random.choices(string.ascii_uppercase, k=4)) + country + "FF"


def eth_address() -> str:
    return "0x" + secrets.token_hex(20)


def btc_address() -> str:
    return "bc1q" + "".join(random.choices("qpzry9x8gf2tvdw0s3jn54khce6mua7l", k=38))


def crypto_destination(currency: str = "USDT") -> dict[str, str]:
    address = btc_address() if currency == "BTC" else eth_address()
    return {"type": "crypto", "address": address, "network": "BTC" if currency == "BTC" else "ERC20"}


def bank_destination(country: str = "DE") -> dict[str, str]:
    return {"type": "bank", "account_holder": fake.name(), "iban": iban(country), "bic": bic(country)}


def amount(low: str = "1", high: str = "500") -> str:
    value = Decimal(random.uniform(float(low), float(high))).quantize(Decimal("0.01"))
    return str(value)


def idempotency_key(prefix: str = "qa") -> str:
    return f"{prefix}-{secrets.token_hex(8)}"
