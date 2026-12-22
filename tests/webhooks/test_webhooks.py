"""End-to-end webhook tests: the sandbox posts to a receiver the test owns; nothing is mocked."""

import allure
import pytest

from payments_api.clients import PaymentsApi
from payments_api.config import Settings
from payments_api.factories import crypto_destination, idempotency_key
from payments_api.models import WebhookDelivery
from payments_api.polling import wait_until
from payments_api.receiver import WebhookReceiver

pytestmark = [pytest.mark.webhooks, pytest.mark.regression, allure.feature("Webhooks")]


@pytest.mark.smoke
def test_registration_returns_the_secret_exactly_once(api: PaymentsApi, receiver: WebhookReceiver) -> None:
    endpoint = api.webhooks.register_ok(receiver.url, ["deposit.confirmed"])
    assert endpoint.secret
    assert endpoint.secret.startswith("whsec_")
    listed = api.webhooks.list().assert_status(200).data
    assert listed[0]["id"] == endpoint.id
    assert "secret" not in listed[0]
    assert "secret" not in api.webhooks.get(endpoint.id).assert_status(200).data


@pytest.mark.smoke
def test_deposit_confirmation_delivers_a_signed_event(
    api: PaymentsApi, receiver: WebhookReceiver, settings: Settings
) -> None:
    endpoint = api.webhooks.register_ok(receiver.url, ["deposit.confirmed"])
    wallet = api.wallets.create_ok("USDT")
    deposit = api.deposits.create_ok(wallet.id, "42")
    api.simulate.confirm_deposit_ok(deposit.id)

    (hook,) = receiver.wait_for("deposit.confirmed", timeout=settings.webhook_wait_seconds)
    allure.attach(hook.body.decode(), name="webhook body", attachment_type=allure.attachment_type.JSON)
    assert hook.signature_valid(endpoint.secret or ""), (
        "HMAC signature must verify with the registration secret"
    )
    assert not hook.signature_valid("whsec_wrong")
    body = hook.json
    assert body["type"] == "deposit.confirmed"
    assert body["data"]["id"] == deposit.id
    assert body["data"]["amount"] == "42"
    assert body["data"]["status"] == "confirmed"
    assert body["id"].startswith("evt_")
    assert hook.headers["x-sandbox-event-id"] == body["id"]
    assert hook.attempt == 1
    assert hook.headers["content-type"] == "application/json"

    deliveries = api.webhooks.deliveries(endpoint.id)
    assert len(deliveries) == 1
    assert deliveries[0].status == "success"
    assert deliveries[0].response_status == 200
    assert deliveries[0].response_body == "ok"
    assert deliveries[0].duration_ms is not None
    assert deliveries[0].duration_ms >= 0


def test_only_subscribed_events_are_delivered(
    api: PaymentsApi, receiver: WebhookReceiver, settings: Settings
) -> None:
    api.webhooks.register_ok(receiver.url, ["payout.completed"])
    wallet = api.funded_wallet("USDT", "100")  # emits deposit.created + deposit.confirmed: not subscribed
    payout = api.payouts.create_ok(
        wallet.id, "10", crypto_destination(), idempotency_key()
    )  # payout.created: not subscribed
    api.simulate.complete_payout_ok(payout.id)
    (hook,) = receiver.wait_for("payout.completed", timeout=settings.webhook_wait_seconds)
    assert hook.json["data"]["id"] == payout.id
    assert {h.event_type for h in receiver.received} == {"payout.completed"}


def test_wildcard_subscription_receives_the_whole_payout_story(
    api: PaymentsApi, receiver: WebhookReceiver, settings: Settings
) -> None:
    api.webhooks.register_ok(receiver.url, ["*"])
    wallet = api.funded_wallet("USDT", "100")
    payout = api.payouts.create_ok(wallet.id, "10", crypto_destination(), idempotency_key())
    api.simulate.fail_payout(payout.id, reason="bank_rejected").assert_status(200)
    for event in ("deposit.created", "deposit.confirmed", "payout.created", "payout.failed"):
        receiver.wait_for(event, timeout=settings.webhook_wait_seconds)
    failed = receiver.wait_for("payout.failed", timeout=1)[0].json["data"]
    assert failed["status"] == "failed"
    assert failed["failure_reason"] == "bank_rejected"


def test_failed_delivery_is_retried_and_every_attempt_is_logged(
    api: PaymentsApi, flaky_receiver: WebhookReceiver, settings: Settings
) -> None:
    endpoint = api.webhooks.register_ok(flaky_receiver.url, ["webhook.test"])
    event = api.webhooks.send_test(endpoint.id).assert_status(202).data
    assert event["type"] == "webhook.test"

    flaky_receiver.wait_for("webhook.test", attempt=2, timeout=settings.webhook_wait_seconds)
    attempts = sorted(h.attempt for h in flaky_receiver.received)
    assert attempts[:2] == [1, 2]
    assert flaky_receiver.received[0].responded_with == 500

    def successful_deliveries() -> list[WebhookDelivery] | None:
        found = api.webhooks.deliveries(endpoint.id)
        return found if any(d.status == "success" for d in found) else None

    deliveries = wait_until(
        successful_deliveries,
        timeout=settings.webhook_wait_seconds,
        description="a successful delivery record",
    )
    by_attempt = {d.attempt: d for d in deliveries}
    assert by_attempt[1].status == "failed"
    assert by_attempt[1].response_status == 500
    assert "500" in (by_attempt[1].error or "")
    assert by_attempt[2].status == "success"
    assert by_attempt[2].response_status == 200


def test_manual_retry_creates_a_new_attempt(
    api: PaymentsApi, receiver: WebhookReceiver, settings: Settings
) -> None:
    endpoint = api.webhooks.register_ok(receiver.url, ["webhook.test"])
    api.webhooks.send_test(endpoint.id).assert_status(202)
    receiver.wait_for("webhook.test", timeout=settings.webhook_wait_seconds)
    first = api.webhooks.deliveries(endpoint.id)[0]
    retry = api.webhooks.retry(first.id).assert_status(202).data
    assert retry["attempt"] == first.attempt + 1
    receiver.wait_for("webhook.test", attempt=retry["attempt"], timeout=settings.webhook_wait_seconds)
    assert len(api.webhooks.deliveries(endpoint.id)) == 2


def test_deleted_endpoint_stops_receiving(
    api: PaymentsApi, receiver: WebhookReceiver, settings: Settings
) -> None:
    endpoint = api.webhooks.register_ok(receiver.url, ["*"])
    api.webhooks.delete(endpoint.id).assert_status(204)
    assert api.webhooks.get(endpoint.id).assert_status(200).data["active"] is False
    api.funded_wallet("USDT", "5")
    api.webhooks.send_test(endpoint.id).assert_status(202)  # accepted, but inactive endpoints get nothing
    events = api.webhooks.events().assert_status(200)
    assert events.meta["total"] >= 3, "events are still recorded for the merchant"
    assert api.webhooks.deliveries(endpoint.id) == []
    assert receiver.received == []


@pytest.mark.negative
@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"url": "ftp://example.com/hook"}, "validation_error"),
        ({"url": "not a url"}, "validation_error"),
        ({"url": "https://example.com/hook", "events": []}, "validation_error"),
        ({"url": "https://example.com/hook", "events": ["payout.exploded"]}, "unknown_event_type"),
    ],
    ids=["ftp-scheme", "not-a-url", "no-events", "unknown-event"],
)
def test_invalid_registrations_are_rejected(api: PaymentsApi, body: dict, code: str) -> None:
    api.http.post("/v1/webhooks", body).assert_error(422, code)


def test_event_types_catalogue_matches_what_is_emitted(api: PaymentsApi) -> None:
    types = set(api.webhooks.event_types().assert_status(200).data)
    assert {
        "deposit.created",
        "deposit.confirmed",
        "deposit.failed",
        "payout.created",
        "payout.completed",
        "payout.failed",
        "payout.cancelled",
        "webhook.test",
    } <= types
