from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import Paper, Topic
from academicflow.storage.repositories import PaperRepository, PaperTopicRepository


def _topic(session: Session, name: str = "T") -> Topic:
    topic = Topic(name=name, keywords=[])
    session.add(topic)
    session.flush()
    return topic


def _paper(session: Session, arxiv_id: str) -> Paper:
    return PaperRepository(session).save(arxiv_id=arxiv_id, title="x", authors=[])


def test_detach_removes_attachment(db_session: Session) -> None:
    topic = _topic(db_session)
    paper = _paper(db_session, "pt.1")
    repo = PaperTopicRepository(db_session)
    repo.attach(paper.id, topic.id)

    repo.detach(paper.id, topic.id)

    assert repo.is_attached(paper.id, topic.id) is False


def test_detach_missing_raises(db_session: Session) -> None:
    topic = _topic(db_session)
    paper = _paper(db_session, "pt.2")
    repo = PaperTopicRepository(db_session)

    with pytest.raises(RowNotFound):
        repo.detach(paper.id, topic.id)


def test_bulk_set_verified_updates_all_pairs(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = PaperTopicRepository(db_session)
    papers = [_paper(db_session, f"pt.bulk.{i}") for i in range(3)]
    for p in papers:
        repo.attach(p.id, topic.id)

    n = repo.bulk_set_verified(topic.id, [p.id for p in papers], verified=True)

    assert n == 3


def test_bulk_set_verified_empty_is_noop(db_session: Session) -> None:
    topic = _topic(db_session)
    assert PaperTopicRepository(db_session).bulk_set_verified(topic.id, [], True) == 0


def test_bulk_set_verified_unattached_pair_raises(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = PaperTopicRepository(db_session)
    attached = _paper(db_session, "pt.bulk.a")
    loose = _paper(db_session, "pt.bulk.b")
    repo.attach(attached.id, topic.id)

    with pytest.raises(RowNotFound):
        repo.bulk_set_verified(topic.id, [attached.id, loose.id], verified=True)
