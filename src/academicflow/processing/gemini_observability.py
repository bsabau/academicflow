from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session

from academicflow.config import database_url

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GeminiCallRecord:
    skill_class: str
    model: str
    topic_id: int | None
    paper_id: int | None
    latency_ms: int
    prompt_tokens: int | None
    output_tokens: int | None
    total_tokens: int | None
    success: bool
    error_message: str | None
    created_at: datetime
    prompt_text: str | None = None
    response_text: str | None = None


def trace_full_enabled() -> bool:
    return os.environ.get("GEMINI_TRACE_FULL", "").lower() in {"1", "true", "yes"}


GeminiObserver = Callable[[GeminiCallRecord], None]


_context: ContextVar[dict[str, Any]] = ContextVar("gemini_context", default=None)  # type: ignore[arg-type]


def _null_observer(record: GeminiCallRecord) -> None:  # noqa: ARG001
    return None


_observer: GeminiObserver = _null_observer


@contextmanager
def gemini_context(
    *, topic_id: int | None = None, paper_id: int | None = None
) -> Iterator[None]:
    overlay: dict[str, Any] = {}
    if topic_id is not None:
        overlay["topic_id"] = topic_id
    if paper_id is not None:
        overlay["paper_id"] = paper_id

    parent = _context.get() or {}
    token = _context.set({**parent, **overlay})
    try:
        yield
    finally:
        _context.reset(token)


def current_context() -> dict[str, Any]:
    return dict(_context.get() or {})


def set_observer(observer: GeminiObserver) -> None:
    global _observer
    _observer = observer


def clear_observer() -> None:
    global _observer
    _observer = _null_observer


def emit(record: GeminiCallRecord) -> None:
    try:
        _observer(record)
    except Exception as exc:  # noqa: BLE001
        logger.warning("gemini observer raised %s: %s", type(exc).__name__, exc)


_engine_cache: Engine | None = None


def _get_engine() -> Engine | None:
    global _engine_cache
    if _engine_cache is not None:
        return _engine_cache
    url = database_url()
    if not url:
        return None
    _engine_cache = create_engine(url, pool_pre_ping=True)
    return _engine_cache


def _db_observer(record: GeminiCallRecord) -> None:
    from academicflow.storage.repositories import GeminiCallRepository

    engine = _get_engine()
    if engine is None:
        return
    try:
        with Session(engine) as session:
            GeminiCallRepository(session).record(
                skill_class=record.skill_class,
                model=record.model,
                topic_id=record.topic_id,
                paper_id=record.paper_id,
                latency_ms=record.latency_ms,
                prompt_tokens=record.prompt_tokens,
                output_tokens=record.output_tokens,
                total_tokens=record.total_tokens,
                success=record.success,
                error_message=record.error_message,
                prompt_text=record.prompt_text,
                response_text=record.response_text,
            )
            session.commit()
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "failed to persist gemini call (%s): %s", type(exc).__name__, exc
        )


if database_url():
    _observer = _db_observer


def _extract_usage(response: Any) -> tuple[int | None, int | None, int | None]:
    if response is None:
        return None, None, None
    usage = getattr(response, "usage_metadata", None)
    if usage is None:
        return None, None, None
    return (
        getattr(usage, "prompt_token_count", None),
        getattr(usage, "candidates_token_count", None),
        getattr(usage, "total_token_count", None),
    )


def _format_error(exc: BaseException) -> str:
    text = f"{type(exc).__name__}: {exc}"
    return text if len(text) <= 500 else text[:497] + "..."


@contextmanager
def measured_call(
    *,
    skill_class: str,
    model: str,
    capture_response: list[Any] | None = None,
    capture_trace: dict[str, str] | None = None,
) -> Iterator[None]:
    if capture_response is None:
        capture_response = []
    if capture_trace is None:
        capture_trace = {}
    started = time.monotonic()
    error: BaseException | None = None
    try:
        yield
    except BaseException as exc:  # noqa: BLE001
        error = exc
        raise
    finally:
        latency_ms = int((time.monotonic() - started) * 1000)
        response = capture_response[0] if capture_response else None
        prompt_tokens, output_tokens, total_tokens = _extract_usage(response)
        ctx = current_context()
        emit(
            GeminiCallRecord(
                skill_class=skill_class,
                model=model,
                topic_id=ctx.get("topic_id"),
                paper_id=ctx.get("paper_id"),
                latency_ms=latency_ms,
                prompt_tokens=prompt_tokens,
                output_tokens=output_tokens,
                total_tokens=total_tokens,
                success=error is None,
                error_message=_format_error(error) if error is not None else None,
                created_at=datetime.now(UTC),
                prompt_text=capture_trace.get("prompt"),
                response_text=capture_trace.get("response"),
            )
        )
