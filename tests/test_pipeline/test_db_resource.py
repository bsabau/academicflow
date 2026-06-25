from __future__ import annotations

from sqlalchemy.engine import Engine

from academicflow.pipeline.resources import DbResource


def test_session_reuses_cached_engine(engine: Engine) -> None:
    db = DbResource(database_url=engine.url.render_as_string(hide_password=False))

    with db.session() as s1:
        first = s1.get_bind()
    with db.session() as s2:
        second = s2.get_bind()

    assert first is second
