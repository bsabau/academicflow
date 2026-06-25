from __future__ import annotations

import logging
import random
import time

import httpx

DEFAULT_TIMEOUT = 30.0

RETRY_MAX_ATTEMPTS = 5
RETRY_INITIAL_WAIT = 10.0
RETRY_MAX_WAIT = 120.0
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})

_log = logging.getLogger(__name__)


class PdfDownloadError(Exception):
    pass


def _is_transient(exc: httpx.HTTPError) -> bool:
    if isinstance(exc, httpx.TransportError):
        return True
    response = getattr(exc, "response", None)
    return response is not None and response.status_code in RETRYABLE_STATUS_CODES


def download_pdf(url: str, timeout: float = DEFAULT_TIMEOUT) -> bytes:
    wait = RETRY_INITIAL_WAIT
    for attempt in range(1, RETRY_MAX_ATTEMPTS + 1):
        try:
            response = httpx.get(url, timeout=timeout, follow_redirects=True)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            if not _is_transient(exc) or attempt == RETRY_MAX_ATTEMPTS:
                raise PdfDownloadError(f"Failed to download {url}: {exc}") from exc
            sleep_for = wait / 2 + random.uniform(0, wait / 2)
            _log.warning(
                f"PDF download transient error for {url} "
                f"(attempt {attempt}/{RETRY_MAX_ATTEMPTS}); "
                f"sleeping {sleep_for:.1f}s before retry"
            )
            time.sleep(sleep_for)
            wait = min(wait * 2, RETRY_MAX_WAIT)
            continue

        content_type = response.headers.get("content-type", "")
        if "pdf" not in content_type.lower() and not response.content.startswith(
            b"%PDF"
        ):
            raise PdfDownloadError(
                f"Response from {url} is not a PDF (content-type={content_type!r})"
            )
        return response.content

    raise PdfDownloadError(f"Failed to download {url}: retries exhausted")
