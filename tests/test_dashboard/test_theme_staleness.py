from __future__ import annotations

from datetime import UTC, datetime, timedelta

from sqlalchemy.orm import Session

from academicflow.dashboard.queries import theme_staleness
from academicflow.storage.models import (
    LiteratureReview,
    Paper,
    PaperSynthesis,
    Theme,
    ThemeSynthesis,
    Topic,
)
from academicflow.storage.repositories import PaperRepository


def _topic(session: Session) -> Topic:
    topic = Topic(name="T", keywords=[])
    session.add(topic)
    session.flush()
    return topic


def _theme(session: Session, topic: Topic, updated_at: datetime) -> Theme:
    theme = Theme(topic_id=topic.id, name="x", description=None)
    session.add(theme)
    session.flush()
    theme.updated_at = updated_at
    session.flush()
    return theme


def _paper(session: Session, topic: Topic) -> Paper:
    from academicflow.storage.repositories import PaperTopicRepository

    paper = PaperRepository(session).save(
        arxiv_id=f"a-{topic.id}", title="t", authors=["x"]
    )
    PaperTopicRepository(session).attach(paper.id, topic.id)
    return paper


def test_no_themes_returns_false_flags(db_session: Session) -> None:
    topic = _topic(db_session)
    result = theme_staleness(db_session, topic.id)
    assert result.matrix_synth_stale is False
    assert result.lit_review_stale is False


def test_no_downstream_artifacts_returns_false_flags(db_session: Session) -> None:
    topic = _topic(db_session)
    _theme(db_session, topic, updated_at=datetime.now(UTC))
    result = theme_staleness(db_session, topic.id)
    assert result.matrix_synth_stale is False
    assert result.lit_review_stale is False


def test_theme_edit_after_matrix_synthesis_flags_stale(db_session: Session) -> None:
    topic = _topic(db_session)
    paper = _paper(db_session, topic)
    base = datetime(2026, 5, 21, 12, 0, tzinfo=UTC)
    theme = _theme(db_session, topic, updated_at=base)

    ts = ThemeSynthesis(theme_id=theme.id, content="cell", generated_at=base)
    ps = PaperSynthesis(
        paper_id=paper.id, topic_id=topic.id, content="cell", generated_at=base
    )
    db_session.add_all([ts, ps])
    db_session.flush()

    theme.updated_at = base + timedelta(minutes=5)
    db_session.flush()

    result = theme_staleness(db_session, topic.id)
    assert result.matrix_synth_stale is True
    assert result.lit_review_stale is False


def test_theme_edit_after_lit_review_flags_review_stale(db_session: Session) -> None:
    topic = _topic(db_session)
    base = datetime(2026, 5, 21, 12, 0, tzinfo=UTC)
    theme = _theme(db_session, topic, updated_at=base)

    review = LiteratureReview(
        topic_id=topic.id,
        title="r",
        content_md="# r",
        paper_count=0,
        theme_count=1,
        model_used="x",
        generated_at=base,
    )
    db_session.add(review)
    db_session.flush()

    theme.updated_at = base + timedelta(minutes=5)
    db_session.flush()

    result = theme_staleness(db_session, topic.id)
    assert result.lit_review_stale is True


def test_synthesis_newer_than_theme_is_fresh(db_session: Session) -> None:
    topic = _topic(db_session)
    paper = _paper(db_session, topic)
    base = datetime(2026, 5, 21, 12, 0, tzinfo=UTC)
    theme = _theme(db_session, topic, updated_at=base)

    fresh = base + timedelta(minutes=5)
    db_session.add_all(
        [
            ThemeSynthesis(theme_id=theme.id, content="c", generated_at=fresh),
            PaperSynthesis(
                paper_id=paper.id, topic_id=topic.id, content="c", generated_at=fresh
            ),
            LiteratureReview(
                topic_id=topic.id,
                title="r",
                content_md="# r",
                paper_count=0,
                theme_count=1,
                model_used="x",
                generated_at=fresh,
            ),
        ]
    )
    db_session.flush()

    result = theme_staleness(db_session, topic.id)
    assert result.matrix_synth_stale is False
    assert result.lit_review_stale is False
