from __future__ import annotations

from sqlalchemy.orm import Session

from academicflow.storage.models import Theme, ThemeSynthesis, Topic
from academicflow.storage.repositories import (
    ThemeSynthesisInput,
    ThemeSynthesisRepository,
)


def _topic_with_themes(
    session: Session, names: tuple[str, ...] = ("a", "b")
) -> tuple[Topic, list[Theme]]:
    topic = Topic(name="T", keywords=[])
    session.add(topic)
    session.flush()
    themes: list[Theme] = []
    for name in names:
        t = Theme(topic_id=topic.id, name=name, description=None)
        session.add(t)
        session.flush()
        themes.append(t)
    return topic, themes


def test_upsert_and_get_by_topic(db_session: Session) -> None:
    topic, themes = _topic_with_themes(db_session)
    repo = ThemeSynthesisRepository(db_session)

    repo.upsert_many(
        [
            ThemeSynthesisInput(
                theme_id=themes[0].id, content="alpha", model_used="m1"
            ),
            ThemeSynthesisInput(theme_id=themes[1].id, content="beta", model_used="m1"),
        ]
    )

    rows = repo.get_by_topic(topic.id)
    assert {(r.theme_id, r.content) for r in rows} == {
        (themes[0].id, "alpha"),
        (themes[1].id, "beta"),
    }
    assert all(r.model_used == "m1" for r in rows)


def test_upsert_replaces_existing_row(db_session: Session) -> None:
    topic, themes = _topic_with_themes(db_session, names=("only",))
    repo = ThemeSynthesisRepository(db_session)

    repo.upsert_many(
        [ThemeSynthesisInput(theme_id=themes[0].id, content="v1", model_used="m1")]
    )
    repo.upsert_many(
        [ThemeSynthesisInput(theme_id=themes[0].id, content="v2", model_used="m2")]
    )

    rows = repo.get_by_topic(topic.id)
    assert len(rows) == 1
    assert rows[0].content == "v2"
    assert rows[0].model_used == "m2"


def test_empty_upsert_is_noop(db_session: Session) -> None:
    topic, _ = _topic_with_themes(db_session)
    repo = ThemeSynthesisRepository(db_session)
    repo.upsert_many([])
    assert repo.get_by_topic(topic.id) == []


def test_theme_delete_cascades_to_synthesis(db_session: Session) -> None:
    topic, themes = _topic_with_themes(db_session, names=("only",))
    repo = ThemeSynthesisRepository(db_session)
    repo.upsert_many([ThemeSynthesisInput(theme_id=themes[0].id, content="x")])

    db_session.delete(themes[0])
    db_session.flush()

    assert repo.get_by_topic(topic.id) == []
    assert db_session.query(ThemeSynthesis).count() == 0
