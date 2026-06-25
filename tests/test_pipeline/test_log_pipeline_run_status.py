from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from unittest.mock import MagicMock

from dagster import build_asset_context
from sqlalchemy.orm import Session

from academicflow.pipeline.assets.processing import (
    ExtractionAgentOutcome,
    log_pipeline_run,
)
from academicflow.pipeline.config import PipelineConfig
from academicflow.storage.enums import PipelineStatus
from academicflow.storage.models import PipelineRun, Topic
from academicflow.storage.repositories import PipelineRunRepository


def _db_bound_to(session: Session) -> MagicMock:
    db = MagicMock()

    @contextmanager
    def _fake_session():
        yield session

    db.session.side_effect = _fake_session
    return db


def _run_with_outcome(session: Session, outcome: ExtractionAgentOutcome) -> int:
    return log_pipeline_run(
        context=build_asset_context(),
        pipeline_config=PipelineConfig(topic_name="T"),
        db=_db_bound_to(session),
        fetch_new_papers=[],
        ensure_paper_rows=[],
        run_extraction_agent=outcome,
        generate_embeddings=0,
        run_contradiction_agent=0,
    )


def test_all_failures_record_failed_and_keep_watermark(db_session: Session) -> None:
    topic = Topic(name="T", keywords=["k"])
    db_session.add(topic)
    db_session.flush()
    repo = PipelineRunRepository(db_session)
    watermark = datetime(2026, 5, 1, 8, 0, tzinfo=UTC)
    prior = repo.save(topic.id, status=PipelineStatus.SUCCESS, finished_at=watermark)

    run_id = _run_with_outcome(
        db_session, ExtractionAgentOutcome(failed_count=3, input_count=3)
    )

    run = db_session.get(PipelineRun, run_id)
    assert run is not None
    assert run.status == PipelineStatus.FAILED
    assert repo.get_last_successful_for_topic(topic.id).id == prior.id


def test_partial_failures_record_partial(db_session: Session) -> None:
    topic = Topic(name="T", keywords=["k"])
    db_session.add(topic)
    db_session.flush()
    repo = PipelineRunRepository(db_session)
    prior = repo.save(
        topic.id,
        status=PipelineStatus.SUCCESS,
        finished_at=datetime(2026, 5, 1, 8, 0, tzinfo=UTC),
    )

    run_id = _run_with_outcome(
        db_session, ExtractionAgentOutcome(failed_count=1, input_count=3)
    )

    run = db_session.get(PipelineRun, run_id)
    assert run is not None
    assert run.status == PipelineStatus.PARTIAL
    assert repo.get_last_successful_for_topic(topic.id).id == prior.id


def test_failed_and_reused_counts_persist(db_session: Session) -> None:
    topic = Topic(name="T", keywords=["k"])
    db_session.add(topic)
    db_session.flush()

    run_id = _run_with_outcome(
        db_session,
        ExtractionAgentOutcome(failed_count=2, input_count=5, reused_count=3),
    )

    run = db_session.get(PipelineRun, run_id)
    assert run is not None
    assert run.papers_failed == 2
    assert run.papers_reused == 3


def test_clean_run_records_success(db_session: Session) -> None:
    topic = Topic(name="T", keywords=["k"])
    db_session.add(topic)
    db_session.flush()

    run_id = _run_with_outcome(
        db_session, ExtractionAgentOutcome(failed_count=0, input_count=5)
    )

    run = db_session.get(PipelineRun, run_id)
    assert run is not None
    assert run.status == PipelineStatus.SUCCESS
