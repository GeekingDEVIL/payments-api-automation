"""Webhook signature verification, implemented independently of the system under test."""

import hashlib
import hmac
import time

HEADER = "X-Sandbox-Signature"


def compute(secret: str, timestamp: int, body: bytes) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def verify(secret: str, header: str, body: bytes, tolerance_seconds: int = 300) -> bool:
    try:
        parts = dict(p.split("=", 1) for p in header.split(","))
        timestamp, provided = int(parts["t"]), parts["v1"]
    except (KeyError, ValueError):
        return False
    if abs(int(time.time()) - timestamp) > tolerance_seconds:
        return False
    return hmac.compare_digest(compute(secret, timestamp, body), provided)
