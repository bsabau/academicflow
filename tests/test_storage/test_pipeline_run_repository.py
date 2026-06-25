from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from academicflow.storage.enums import PipelineSource, PipelineStatus
from academicflow.storage.models import Topic
from academicflow.storage.repositories import PipelineRunRepository


def _topic(session: Session, name: str = "T") -> Topic:
    t = Topic(name=name, keywords=[])
    session.add(t)
    session.flush()
    return t


def test_save_persists_run_with_defaults(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = PipelineRunRepository(db_session)

    run = repo.save(topic_id=topic.id, status=PipelineStatus.RUNNING)

    assert run.id is not None
    assert run.status == PipelineStatus.RUNNING
    assert run.papers_scanned == 0
    assert run.papers_added == 0
    assert run.finished_at is None
    assert run.started_at is not None


def test_save_persists_run_with_finish_data(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = PipelineRunRepository(db_session)
    finished = datetime.now(UTC)

    run = repo.save(
        topic_id=topic.id,
        status=PipelineStatus.SUCCESS,
        papers_scanned=10,
        papers_added=3,
        finished_at=finished,
    )

    assert run.papers_scanned == 10
    assert run.papers_added == 3
    assert run.finished_at == finished


def test_get_last_n_returns_most_recent_first(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = PipelineRunRepository(db_session)
    r1 = repo.save(topic.id, status=PipelineStatus.SUCCESS)
    r2 = repo.save(topic.id, status=PipelineStatus.SUCCESS)
    r3 = repo.save(topic.id, status=PipelineStatus.FAILED)

    result = repo.get_last_n(topic.id, 2)

    assert [r.id for r in result] == [r3.id, r2.id]
    _ = r1


def test_get_last_n_filters_by_topic(db_session: Session) -> None:
    topic_a = _topic(db_session, "A")
    topic_b = _topic(db_session, "B")
    repo = PipelineRunRepository(db_session)
    a = repo.save(topic_a.id, status=PipelineStatus.SUCCESS)
    repo.save(topic_b.id, status=PipelineStatus.SUCCESS)

    result = repo.get_last_n(topic_a.id, 10)

    assert [r.id for r in result] == [a.id]


def test_get_last_n_empty(db_session: Session) -> None:
    repo = PipelineRunRepository(db_session)
    assert repo.get_last_n(999, 5) == []


def test_upsert_dashboard_state_machine_queued_running_success(
    db_session: Session,
) -> None:
    topic = _topic(db_session)
    repo = PipelineRunRepository(db_session)
    run_id = "dagster-run-abc"

    queued = repo.upsert_by_dagster_run_id(
        dagster_run_id=run_id,
        topic_id=topic.id,
        status=PipelineStatus.QUEUED,
        source=PipelineSource.MANUAL,
    )
    started_at = queued.started_at

    running = repo.upsert_by_dagster_run_id(
        dagster_run_id=run_id,
        topic_id=topic.id,
        status=PipelineStatus.RUNNING,
        source=PipelineSource.MANUAL,
    )
    assert running.id == queued.id
    assert running.status == PipelineStatus.RUNNING
    assert running.started_at == started_at

    finished = datetime.now(UTC)
    success = repo.upsert_by_dagster_run_id(
        dagster_run_id=run_id,
        topic_id=topic.id,
        status=PipelineStatus.SUCCESS,
        source=PipelineSource.MANUAL,
        papers_scanned=12,
        papers_added=5,
        finished_at=finished,
    )
    assert success.id == queued.id
    assert success.status == PipelineStatus.SUCCESS
    assert success.papers_scanned == 12
    assert success.papers_added == 5
    assert success.finished_at == finished
    assert success.started_at == started_at


def test_upsert_failure_sensor_replaces_running(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = PipelineRunRepository(db_session)
    run_id = "dagster-run-fail"

    repo.upsert_by_dagster_run_id(
        dagster_run_id=run_id,
        topic_id=topic.id,
        status=PipelineStatus.QUEUED,
        source=PipelineSource.MANUAL,
    )
    repo.upsert_by_dagster_run_id(
        dagster_run_id=run_id,
        topic_id=topic.id,
        status=PipelineStatus.RUNNING,
        source=PipelineSource.MANUAL,
    )
    finished = datetime.now(UTC)
    failed = repo.upsert_by_dagster_run_id(
        dagster_run_id=run_id,
        topic_id=topic.id,
        status=PipelineStatus.FAILED,
        source=PipelineSource.MANUAL,
        finished_at=finished,
    )

    rows = repo.get_last_n(topic.id, 10)
    assert len(rows) == 1
    assert rows[0].id == failed.id
    assert rows[0].status == PipelineStatus.FAILED
    assert rows[0].finished_at == finished


def test_get_last_successful_for_topic_none_when_empty(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = PipelineRunRepository(db_session)
    assert repo.get_last_successful_for_topic(topic.id) is None


def test_get_last_successful_for_topic_ignores_non_success(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = PipelineRunRepository(db_session)
    now = datetime.now(UTC)
    repo.save(topic.id, status=PipelineStatus.FAILED, finished_at=now)
    repo.save(topic.id, status=PipelineStatus.CANCELED, finished_at=now)
    repo.save(topic.id, status=PipelineStatus.RUNNING)

    assert repo.get_last_successful_for_topic(topic.id) is None


def test_get_last_successful_for_topic_returns_newest_finished(
    db_session: Session,
) -> None:
    topic = _topic(db_session)
    repo = PipelineRunRepository(db_session)
    older = datetime(2026, 5, 10, 9, 0, tzinfo=UTC)
    newer = datetime(2026, 5, 12, 9, 0, tzinfo=UTC)
    repo.save(topic.id, status=PipelineStatus.SUCCESS, finished_at=older)
    expected = repo.save(topic.id, status=PipelineStatus.SUCCESS, finished_at=newer)
    repo.save(
        topic.id, status=PipelineStatus.FAILED, finished_at=newer + timedelta(days=1)
    )

    got = repo.get_last_successful_for_topic(topic.id)
    assert got is not None
    assert got.id == expected.id
    assert got.finished_at == newer


def test_get_last_successful_for_topic_scoped_to_topic(db_session: Session) -> None:
    topic_a = _topic(db_session, "A")
    topic_b = _topic(db_session, "B")
    repo = PipelineRunRepository(db_session)
    finished = datetime.now(UTC)
    repo.save(topic_b.id, status=PipelineStatus.SUCCESS, finished_at=finished)

    assert repo.get_last_successful_for_topic(topic_a.id) is None
