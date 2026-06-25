from sqlalchemy.orm import Session

from academicflow.storage.enums import PipelineSource, PipelineStatus
from academicflow.storage.models import Topic
from academicflow.storage.repositories import PipelineRunRepository


def _topic(session: Session) -> Topic:
    t = Topic(name="T", keywords=[])
    session.add(t)
    session.flush()
    return t


def test_save_defaults_source_to_scheduled(db_session: Session) -> None:
    topic = _topic(db_session)
    run = PipelineRunRepository(db_session).save(
        topic.id, status=PipelineStatus.SUCCESS
    )
    assert run.source == PipelineSource.SCHEDULED


def test_save_persists_explicit_source(db_session: Session) -> None:
    topic = _topic(db_session)
    run = PipelineRunRepository(db_session).save(
        topic.id, status=PipelineStatus.SUCCESS, source=PipelineSource.BACKFILL
    )
    assert run.source == PipelineSource.BACKFILL
