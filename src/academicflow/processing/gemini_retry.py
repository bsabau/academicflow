from __future__ import annotations

import time
from collections.abc import Callable

from google.genai.errors import APIError

RETRY_MAX_ATTEMPTS = 5
RETRY_INITIAL_WAIT = 10.0
RETRY_MAX_WAIT = 120.0
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})

LogFn = Callable[[str], None]


def retryable_code(exc: BaseException) -> int | None:
    if not isinstance(exc, APIError):
        return None
    code = getattr(exc, "code", None)
    if code in RETRYABLE_STATUS_CODES:
        return int(code)
    return None


def call_with_retry[T](fn: Callable[[], T], *, log: LogFn, what: str) -> T:
    wait = RETRY_INITIAL_WAIT
    for attempt in range(1, RETRY_MAX_ATTEMPTS + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 — re-raised below if not transient
            code = retryable_code(exc)
            if code is None or attempt == RETRY_MAX_ATTEMPTS:
                raise
            log(
                f"{what} transient error {code} "
                f"(attempt {attempt}/{RETRY_MAX_ATTEMPTS}); "
                f"sleeping {wait:.0f}s before retry"
            )
            time.sleep(wait)
            wait = min(wait * 2, RETRY_MAX_WAIT)
    raise RuntimeError("call_with_retry exited loop without result")
