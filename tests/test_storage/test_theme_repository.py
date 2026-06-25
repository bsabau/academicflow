from __future__ import annotations

import pytest
from sqlalchemy.orm import Session

from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import Paper, PaperSynthesis, Theme, Topic
from academicflow.storage.repositories import ThemeRepository


def _topic(session: Session, name: str = "T") -> Topic:
    topic = Topic(name=name, keywords=[])
    session.add(topic)
    session.flush()
    return topic


def _theme(session: Session, topic: Topic, name: str, verified: bool = False) -> Theme:
    theme = Theme(
        topic_id=topic.id, name=name, description="d", is_human_verified=verified
    )
    session.add(theme)
    session.flush()
    return theme


def test_get_by_topic_default_returns_all(db_session: Session) -> None:
    topic = _topic(db_session)
    t1 = _theme(db_session, topic, "a", verified=True)
    t2 = _theme(db_session, topic, "b", verified=False)

    out = ThemeRepository(db_session).get_by_topic(topic.id)
    assert [t.id for t in out] == [t1.id, t2.id]


def test_get_by_topic_only_verified(db_session: Session) -> None:
    topic = _topic(db_session)
    t1 = _theme(db_session, topic, "a", verified=True)
    _theme(db_session, topic, "b", verified=False)

    out = ThemeRepository(db_session).get_by_topic(topic.id, only_verified=True)
    assert [t.id for t in out] == [t1.id]


def test_set_human_verified_toggles(db_session: Session) -> None:
    topic = _topic(db_session)
    t = _theme(db_session, topic, "a", verified=False)
    repo = ThemeRepository(db_session)

    flipped = repo.set_human_verified(t.id, is_verified=True)
    assert flipped.is_human_verified is True

    cleared = repo.set_human_verified(t.id, is_verified=False)
    assert cleared.is_human_verified is False


def test_set_human_verified_missing_raises(db_session: Session) -> None:
    with pytest.raises(RowNotFound):
        ThemeRepository(db_session).set_human_verified(99999)


def test_replace_for_topic_resets_verification(db_session: Session) -> None:
    topic = _topic(db_session)
    _theme(db_session, topic, "old", verified=True)

    ThemeRepository(db_session).replace_for_topic(topic.id, [("new", "d", [])])

    survivors = ThemeRepository(db_session).get_by_topic(topic.id)
    assert [t.name for t in survivors] == ["new"]
    assert all(t.is_human_verified is False for t in survivors)


def test_replace_for_topic_wipes_paper_syntheses(db_session: Session) -> None:
    topic = _topic(db_session)
    paper = Paper(arxiv_id="2401.00001", title="P", authors=[])
    db_session.add(paper)
    db_session.flush()

    _theme(db_session, topic, "old")
    db_session.add(PaperSynthesis(paper_id=paper.id, topic_id=topic.id, content="prev"))
    db_session.flush()

    ThemeRepository(db_session).replace_for_topic(topic.id, [("new", "d", [])])

    survivors = (
        db_session.query(PaperSynthesis)
        .filter(PaperSynthesis.topic_id == topic.id)
        .all()
    )
    assert survivors == []


def test_update_name_and_description_persists_and_bumps_updated_at(
    db_session: Session,
) -> None:
    import time as _time

    topic = _topic(db_session)
    t = _theme(db_session, topic, "Methods")
    original_updated = t.updated_at
    _time.sleep(0.05)

    updated = ThemeRepository(db_session).update_name_and_description(
        t.id, name="Evaluation methodology", description="how the authors evaluate"
    )

    assert updated.name == "Evaluation methodology"
    assert updated.description == "how the authors evaluate"
    db_session.refresh(updated)
    assert updated.updated_at >= original_updated


def test_update_name_and_description_strips_and_rejects_empty(
    db_session: Session,
) -> None:
    topic = _topic(db_session)
    t = _theme(db_session, topic, "Methods")
    repo = ThemeRepository(db_session)

    with pytest.raises(ValueError, match="non-empty"):
        repo.update_name_and_description(t.id, name="   ", description="d")

    updated = repo.update_name_and_description(t.id, name="X", description="   ")
    assert updated.description is None


def test_update_name_and_description_missing_theme_raises(
    db_session: Session,
) -> None:
    with pytest.raises(RowNotFound, match="not found"):
        ThemeRepository(db_session).update_name_and_description(
            99999, name="x", description="y"
        )


def test_create_strips_and_rejects_empty_name(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = ThemeRepository(db_session)

    with pytest.raises(ValueError, match="non-empty"):
        repo.create(topic.id, name="   ", description="d")

    created = repo.create(topic.id, name="  Methods  ", description="   ")
    assert created.name == "Methods"
    assert created.description is None
