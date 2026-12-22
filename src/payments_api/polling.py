import time
from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


class PollTimeoutError(AssertionError):
    pass


def wait_until[T](
    probe: Callable[[], T | None],
    *,
    timeout: float,
    interval: float = 0.25,
    description: str = "condition",
) -> T:
    """Poll `probe` until it returns a truthy value; raise with the last value on timeout."""
    deadline = time.monotonic() + timeout
    last: T | None = None
    while time.monotonic() < deadline:
        last = probe()
        if last:
            return last
        time.sleep(interval)
    raise PollTimeoutError(f"Timed out after {timeout}s waiting for {description}; last value: {last!r}")
