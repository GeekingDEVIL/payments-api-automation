"""Responses are validated against the API's own OpenAPI document, fetched live. A field renamed in the
implementation but not the spec, or the other way round, fails here before any consumer notices."""

import allure
import pytest

from payments_api.clients import AdminClient, PaymentsApi
from payments_api.factories import crypto_destination, idempotency_key, merchant_payload
from payments_api.models import Wallet
from payments_api.schema import OpenApiContract

pytestmark = [pytest.mark.contract, pytest.mark.regression, allure.feature("Contract")]

EXPECTED_PATHS = {
    "/health", "/ready",
    "/v1/admin/merchants", "/v1/admin/merchants/{merchant_id}/rotate-key",
    "/v1/me", "/v1/wallets", "/v1/wallets/{wallet_id}",
    "/v1/deposits", "/v1/deposits/{deposit_id}",
    "/v1/payouts", "/v1/payouts/{payout_id}", "/v1/payouts/{payout_id}/cancel",
    "/v1/transactions", "/v1/reports/transactions.csv",
    "/v1/webhooks", "/v1/webhooks/{endpoint_id}", "/v1/webhooks/{endpoint_id}/test",
    "/v1/webhooks/{endpoint_id}/deliveries", "/v1/webhook-deliveries/{delivery_id}/retry",
    "/v1/webhook-events", "/v1/webhook-event-types",
    "/v1/simulate/deposits/{deposit_id}/confirm", "/v1/simulate/deposits/{deposit_id}/fail",
    "/v1/simulate/payouts/{payout_id}/complete", "/v1/simulate/payouts/{payout_id}/fail",
}  # fmt: skip


def test_all_expected_operations_are_published(contract: OpenApiContract) -> None:
    missing = EXPECTED_PATHS - set(contract.paths)
    assert not missing, f"paths missing from the OpenAPI document: {sorted(missing)}"


def test_every_operation_has_a_summary_and_a_tag(contract: OpenApiContract) -> None:
    gaps = [
        f"{method.upper()} {path}"
        for path, item in contract.paths.items()
        for method, op in item.items()
        if not op.get("summary") or not op.get("tags")
    ]
    assert not gaps, f"operations without summary/tags: {gaps}"


def test_request_schemas_declare_the_documented_fields(contract: OpenApiContract) -> None:
    payout = contract.schemas["PayoutCreate"]
    assert set(payout["required"]) == {"wallet_id", "amount", "destination"}
    destination = payout["properties"]["destination"]
    assert "discriminator" in destination
    assert destination["discriminator"]["propertyName"] == "type"
    assert set(contract.schemas["BankDestination"]["required"]) >= {"type", "account_holder", "iban", "bic"}


def test_wallet_response_conforms(api: PaymentsApi, contract: OpenApiContract) -> None:
    body = api.wallets.create("USDT").assert_status(201).data
    contract.assert_conforms(body, "WalletOut")


def test_deposit_response_conforms(api: PaymentsApi, contract: OpenApiContract) -> None:
    wallet = api.wallets.create_ok("ETH")
    pending = api.deposits.create(wallet.id, "1.5").assert_status(201).data
    contract.assert_conforms(pending, "DepositOut")
    confirmed = api.simulate.confirm_deposit(pending["id"]).assert_status(200).data
    contract.assert_conforms(confirmed, "DepositOut")


def test_payout_response_conforms_in_every_state(
    api: PaymentsApi, usdt_wallet: Wallet, contract: OpenApiContract
) -> None:
    created = (
        api.payouts.create(usdt_wallet.id, "10", crypto_destination(), idempotency_key())
        .assert_status(201)
        .data
    )
    contract.assert_conforms(created, "PayoutOut")
    completed = api.simulate.complete_payout(created["id"]).assert_status(200).data
    contract.assert_conforms(completed, "PayoutOut")
    failed_source = (
        api.payouts.create(usdt_wallet.id, "10", crypto_destination(), idempotency_key())
        .assert_status(201)
        .data
    )
    contract.assert_conforms(
        api.simulate.fail_payout(failed_source["id"]).assert_status(200).data, "PayoutOut"
    )


def test_ledger_and_webhook_responses_conform(
    api: PaymentsApi, usdt_wallet: Wallet, contract: OpenApiContract
) -> None:
    for entry in api.transactions.list(wallet_id=usdt_wallet.id).assert_status(200).data:
        contract.assert_conforms(entry, "LedgerEntryOut")
    endpoint = api.webhooks.register("https://example.com/hook").assert_status(201).data
    contract.assert_conforms(endpoint, "WebhookWithSecret")
    contract.assert_conforms(api.webhooks.get(endpoint["id"]).assert_status(200).data, "WebhookOut")
    event = api.webhooks.send_test(endpoint["id"]).assert_status(202).data
    contract.assert_conforms(event, "WebhookEventOut")


def test_merchant_responses_conform(admin: AdminClient, contract: OpenApiContract) -> None:
    created = admin.create_merchant(**merchant_payload()).assert_status(201).data
    contract.assert_conforms(created, "MerchantWithKey")
    for merchant in admin.list_merchants(limit=5).assert_status(200).data:
        contract.assert_conforms(merchant, "MerchantOut")


def test_contract_validator_detects_a_violation(contract: OpenApiContract) -> None:
    broken = {
        "id": "wal_x",
        "currency": "USDT",
        "available_balance": 1.0,
        "pending_balance": "0",
        "created_at": "2026-01-01T00:00:00",
    }
    violations = contract.validate(broken, "WalletOut")
    assert violations
    assert any("available_balance" in v for v in violations), violations
