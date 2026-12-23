"""Lightweight latency guard. Not a load test: it catches an endpoint that became slow, not capacity limits."""

import statistics

import allure
import pytest

from payments_api.clients import PaymentsApi
from payments_api.config import Settings
from payments_api.models import Wallet

pytestmark = [pytest.mark.slo, allure.feature("Performance"), allure.story("Response-time objectives")]


def percentile(values: list[float], pct: float) -> float:
    ordered = sorted(values)
    index = min(len(ordered) - 1, round(pct / 100 * len(ordered) + 0.5) - 1)
    return ordered[index]


def record(name: str, samples: list[float], budget_ms: int) -> None:
    p50, p95, worst = statistics.median(samples), percentile(samples, 95), max(samples)
    allure.attach(
        f"samples={len(samples)}\np50={p50:.1f} ms\np95={p95:.1f} ms\nmax={worst:.1f} ms\nbudget p95<{budget_ms} ms",
        name=f"{name} timings",
        attachment_type=allure.attachment_type.TEXT,
    )
    assert p95 < budget_ms, (
        f"{name}: p95 {p95:.0f} ms exceeds {budget_ms} ms (p50 {p50:.0f}, max {worst:.0f})"
    )


def warm_up(api: PaymentsApi, wallet: Wallet) -> None:
    """One untimed call so the first sample is not paying for connection setup and cold caches.

    With 20 samples the p95 is the slowest one, so a single cold request would fail the guard
    on its own without telling us anything about the endpoint.
    """
    api.wallets.get(wallet.id).assert_status(200)


def test_wallet_read_latency(api: PaymentsApi, usdt_wallet: Wallet, settings: Settings) -> None:
    warm_up(api, usdt_wallet)
    samples = [
        api.wallets.get(usdt_wallet.id).assert_status(200).elapsed_ms for _ in range(settings.slo_samples)
    ]
    record("GET /v1/wallets/{id}", samples, settings.slo_p95_ms)


def test_deposit_creation_latency(api: PaymentsApi, usdt_wallet: Wallet, settings: Settings) -> None:
    warm_up(api, usdt_wallet)
    samples = [
        api.deposits.create(usdt_wallet.id, "1").assert_status(201).elapsed_ms
        for _ in range(settings.slo_samples)
    ]
    record("POST /v1/deposits", samples, settings.slo_p95_ms)


def test_transaction_list_latency_with_history(
    api: PaymentsApi, usdt_wallet: Wallet, settings: Settings
) -> None:
    for _ in range(30):
        api.simulate.confirm_deposit_ok(api.deposits.create_ok(usdt_wallet.id, "1").id)
    warm_up(api, usdt_wallet)
    samples = [
        api.transactions.list(wallet_id=usdt_wallet.id, limit=50).assert_status(200).elapsed_ms
        for _ in range(settings.slo_samples)
    ]
    record("GET /v1/transactions", samples, settings.slo_p95_ms)
