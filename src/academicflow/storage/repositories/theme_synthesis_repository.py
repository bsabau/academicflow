from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from academicflow.storage.models import Theme, ThemeSynthesis


@dataclass(frozen=True)
class ThemeSynthesisInput:
    theme_id: int
    content: str
    model_used: str | None = None


class ThemeSynthesisRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_topic(self, topic_id: int) -> list[ThemeSynthesis]:
        stmt = (
            select(ThemeSynthesis)
            .join(Theme, Theme.id == ThemeSynthesis.theme_id)
            .where(Theme.topic_id == topic_id)
            .order_by(Theme.id)
        )
        return list(self._session.scalars(stmt))

    def upsert_many(self, rows: list[ThemeSynthesisInput]) -> None:
        if not rows:
            return
        payload = [
            {
                "theme_id": r.theme_id,
                "content": r.content,
                "model_used": r.model_used,
            }
            for r in rows
        ]
        stmt = insert(ThemeSynthesis).values(payload)
        stmt = stmt.on_conflict_do_update(
            index_elements=[ThemeSynthesis.theme_id],
            set_={
                "content": stmt.excluded.content,
                "model_used": stmt.excluded.model_used,
                "generated_at": func.now(),
            },
        )
        self._session.execute(stmt)
        self._session.flush()
