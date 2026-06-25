from datetime import UTC, datetime

from sqlalchemy.orm import Session

from academicflow.storage.enums import PipelineSource, PipelineStatus
from academicflow.storage.models import Topic
from academicflow.storage.repositories import PipelineRunRepository


def _topic(session: Session) -> Topic:
    t = Topic(name="T", keywords=[])
    session.add(t)
    session.flush()
    return t


def test_upsert_inserts_when_dagster_run_id_is_new(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = PipelineRunRepository(db_session)

    run = repo.upsert_by_dagster_run_id(
        dagster_run_id="dagster-abc",
        topic_id=topic.id,
        status=PipelineStatus.RUNNING,
        source=PipelineSource.SCHEDULED,
    )

    assert run.id is not None
    assert run.dagster_run_id == "dagster-abc"
    assert run.status == PipelineStatus.RUNNING


def test_upsert_updates_existing_row_in_place(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = PipelineRunRepository(db_session)

    first = repo.upsert_by_dagster_run_id(
        dagster_run_id="dagster-xyz",
        topic_id=topic.id,
        status=PipelineStatus.RUNNING,
        source=PipelineSource.BACKFILL,
    )
    finished = datetime.now(UTC)
    second = repo.upsert_by_dagster_run_id(
        dagster_run_id="dagster-xyz",
        topic_id=topic.id,
        status=PipelineStatus.SUCCESS,
        source=PipelineSource.BACKFILL,
        papers_scanned=42,
        papers_added=7,
        finished_at=finished,
    )

    assert first.id == second.id
    assert second.status == PipelineStatus.SUCCESS
    assert second.papers_scanned == 42
    assert second.papers_added == 7
    assert second.finished_at == finished


def test_upsert_failure_path_marks_existing_running_row_failed(
    db_session: Session,
) -> None:
    topic = _topic(db_session)
    repo = PipelineRunRepository(db_session)

    repo.upsert_by_dagster_run_id(
        dagster_run_id="dagster-fail",
        topic_id=topic.id,
        status=PipelineStatus.RUNNING,
        source=PipelineSource.SCHEDULED,
    )
    repo.upsert_by_dagster_run_id(
        dagster_run_id="dagster-fail",
        topic_id=topic.id,
        status=PipelineStatus.FAILED,
        source=PipelineSource.SCHEDULED,
        finished_at=datetime.now(UTC),
    )

    rows = repo.get_last_n(topic.id, 5)
    assert len(rows) == 1
    assert rows[0].status == PipelineStatus.FAILED
    assert rows[0].finished_at is not None
