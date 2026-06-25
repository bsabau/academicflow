import pytest
from sqlalchemy.orm import Session

from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import Paper, Topic
from academicflow.storage.repositories import (
    ContradictionRepository,
    PaperTopicRepository,
)


def _seed(db_session: Session) -> tuple[Topic, Paper, Paper]:
    topic = Topic(name="T", keywords=[])
    db_session.add(topic)
    db_session.flush()
    a = Paper(arxiv_id="a.1", title="a", authors=[])
    b = Paper(arxiv_id="b.1", title="b", authors=[])
    db_session.add_all([a, b])
    db_session.flush()
    pt_repo = PaperTopicRepository(db_session)
    pt_repo.attach(a.id, topic.id)
    pt_repo.attach(b.id, topic.id)
    return topic, a, b


def test_save_persists_pending(db_session: Session) -> None:
    topic, a, b = _seed(db_session)
    repo = ContradictionRepository(db_session)

    c = repo.save(a.id, b.id, topic.id, "they disagree", 0.92)

    assert c.id is not None
    assert c.is_confirmed is None
    assert c.similarity_score == pytest.approx(0.92)
    assert c.detection_method == "embedding+llm"


def test_save_accepts_custom_detection_method(db_session: Session) -> None:
    topic, a, b = _seed(db_session)
    repo = ContradictionRepository(db_session)

    c = repo.save(a.id, b.id, topic.id, "manual flag", 0.88, detection_method="manual")

    assert c.detection_method == "manual"


def test_get_by_topic_filters(db_session: Session) -> None:
    topic, a, b = _seed(db_session)
    c_paper = Paper(arxiv_id="c.1", title="c", authors=[])
    db_session.add(c_paper)
    db_session.flush()
    PaperTopicRepository(db_session).attach(c_paper.id, topic.id)
    other_topic = Topic(name="other", keywords=[])
    db_session.add(other_topic)
    db_session.flush()
    repo = ContradictionRepository(db_session)
    c1 = repo.save(a.id, b.id, topic.id, "d1", 0.9)
    c2 = repo.save(a.id, c_paper.id, topic.id, "d2", 0.8)
    repo.save(a.id, b.id, other_topic.id, "d3", 0.7)

    result = repo.get_by_topic(topic.id)

    assert [c.id for c in result] == [c1.id, c2.id]


def test_confirm_sets_true(db_session: Session) -> None:
    topic, a, b = _seed(db_session)
    repo = ContradictionRepository(db_session)
    c = repo.save(a.id, b.id, topic.id, "d", 0.9)

    updated = repo.confirm(c.id)

    assert updated.is_confirmed is True


def test_dismiss_sets_false(db_session: Session) -> None:
    topic, a, b = _seed(db_session)
    repo = ContradictionRepository(db_session)
    c = repo.save(a.id, b.id, topic.id, "d", 0.9)

    updated = repo.dismiss(c.id)

    assert updated.is_confirmed is False


def test_confirm_then_dismiss_toggles(db_session: Session) -> None:
    topic, a, b = _seed(db_session)
    repo = ContradictionRepository(db_session)
    c = repo.save(a.id, b.id, topic.id, "d", 0.9)
    repo.confirm(c.id)

    updated = repo.dismiss(c.id)

    assert updated.is_confirmed is False


def test_confirm_missing_raises(db_session: Session) -> None:
    repo = ContradictionRepository(db_session)
    with pytest.raises(RowNotFound):
        repo.confirm(99999)


def test_dismiss_missing_raises(db_session: Session) -> None:
    repo = ContradictionRepository(db_session)
    with pytest.raises(RowNotFound):
        repo.dismiss(99999)
