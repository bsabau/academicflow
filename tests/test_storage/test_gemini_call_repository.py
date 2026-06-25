from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from academicflow.storage.models import GeminiCall
from academicflow.storage.repositories import GeminiCallRepository


def _record(repo: GeminiCallRepository, **overrides: object) -> GeminiCall:
    defaults: dict[str, object] = {
        "skill_class": "TriageSkill",
        "model": "gemini-3.1-flash-lite",
        "topic_id": None,
        "paper_id": None,
        "latency_ms": 100,
        "prompt_tokens": 200,
        "output_tokens": 50,
        "total_tokens": 250,
        "success": True,
        "error_message": None,
    }
    defaults.update(overrides)
    return repo.record(**defaults)  # type: ignore[arg-type]


def test_record_persists_row(db_session: Session) -> None:
    repo = GeminiCallRepository(db_session)
    row = _record(repo)
    assert row.id is not None
    assert row.skill_class == "TriageSkill"
    assert row.success is True


def test_record_captures_failure(db_session: Session) -> None:
    repo = GeminiCallRepository(db_session)
    row = _record(
        repo,
        success=False,
        error_message="APIError: 429 RESOURCE_EXHAUSTED",
        prompt_tokens=None,
        output_tokens=None,
        total_tokens=None,
    )
    assert row.success is False
    assert row.error_message and "RESOURCE_EXHAUSTED" in row.error_message
    assert row.total_tokens is None


def test_list_recent_orders_by_created_at_desc(db_session: Session) -> None:
    repo = GeminiCallRepository(db_session)
    older = _record(repo, skill_class="ExtractionSkill")
    newer = _record(repo, skill_class="ContradictionSkill")

    rows = repo.list_recent(limit=10)
    assert rows[0].id == newer.id
    assert rows[1].id == older.id


def test_window_summary_counts_calls_tokens_and_failures(db_session: Session) -> None:
    repo = GeminiCallRepository(db_session)
    _record(repo, total_tokens=300)
    _record(repo, total_tokens=400)
    _record(repo, total_tokens=None, success=False, error_message="boom")

    summary = repo.window_summary(hours=24)
    assert summary.calls == 3
    assert summary.total_tokens == 700
    assert summary.failures == 1


def test_window_summary_respects_horizon(db_session: Session) -> None:
    repo = GeminiCallRepository(db_session)
    fresh = _record(repo)
    stale = _record(repo)
    stale.created_at = datetime.now(UTC) - timedelta(hours=72)
    db_session.flush()

    summary = repo.window_summary(hours=24)
    assert summary.calls == 1
    assert fresh.id
