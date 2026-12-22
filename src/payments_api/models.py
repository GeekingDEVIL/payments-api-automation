"""Typed views of API responses. Parsing a response into these is itself a contract check:
a missing field or a float where a string is expected fails loudly."""

from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=False)


class Merchant(Strict):
    id: str
    name: str
    email: str
    created_at: datetime
    api_key: str | None = None


class Wallet(Strict):
    id: str
    currency: str
    available_balance: Decimal
    pending_balance: Decimal
    created_at: datetime


class Deposit(Strict):
    id: str
    wallet_id: str
    amount: Decimal
    currency: str
    status: Literal["pending", "confirmed", "failed"]
    address: str
    tx_hash: str | None
    confirmations: int
    reference: str | None
    failure_reason: str | None
    metadata: dict[str, Any] | None
    created_at: datetime
    confirmed_at: datetime | None


class Payout(Strict):
    id: str
    wallet_id: str
    amount: Decimal
    fee: Decimal
    currency: str
    status: Literal["processing", "completed", "failed", "cancelled"]
    destination_type: Literal["crypto", "bank"]
    destination: dict[str, Any]
    reference: str | None
    tx_hash: str | None
    failure_reason: str | None
    metadata: dict[str, Any] | None
    created_at: datetime
    completed_at: datetime | None


class LedgerEntry(Strict):
    id: str
    wallet_id: str
    type: str
    amount: Decimal
    balance_after: Decimal
    currency: str
    reference_type: str
    reference_id: str
    description: str | None
    created_at: datetime


class WebhookEndpoint(Strict):
    id: str
    url: str
    events: list[str]
    description: str | None
    active: bool
    created_at: datetime
    secret: str | None = None


class WebhookDelivery(Strict):
    id: str
    endpoint_id: str
    event_id: str
    attempt: int
    status: Literal["pending", "success", "failed"]
    response_status: int | None
    response_body: str | None
    error: str | None
    duration_ms: int | None
    created_at: datetime
    delivered_at: datetime | None


class WebhookEvent(Strict):
    id: str
    type: str
    payload: dict[str, Any]
    created_at: datetime


class PageMeta(Strict):
    limit: int
    offset: int
    total: int
    has_more: bool


class ApiError(Strict):
    code: str
    message: str
    details: Any = None
    request_id: str | None = Field(default=None)
