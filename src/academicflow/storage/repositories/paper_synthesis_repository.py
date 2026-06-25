from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from academicflow.storage.models import PaperSynthesis


@dataclass(frozen=True)
class PaperSynthesisInput:
    paper_id: int
    topic_id: int
    content: str
    model_used: str | None = None


class PaperSynthesisRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_topic(self, topic_id: int) -> list[PaperSynthesis]:
        stmt = (
            select(PaperSynthesis)
            .where(PaperSynthesis.topic_id == topic_id)
            .order_by(PaperSynthesis.paper_id)
        )
        return list(self._session.scalars(stmt))

    def upsert_many(self, rows: list[PaperSynthesisInput]) -> None:
        if not rows:
            return
        payload = [
            {
                "paper_id": r.paper_id,
                "topic_id": r.topic_id,
                "content": r.content,
                "model_used": r.model_used,
            }
            for r in rows
        ]
        stmt = insert(PaperSynthesis).values(payload)
        stmt = stmt.on_conflict_do_update(
            index_elements=[PaperSynthesis.paper_id, PaperSynthesis.topic_id],
            set_={
                "content": stmt.excluded.content,
                "model_used": stmt.excluded.model_used,
                "generated_at": func.now(),
            },
        )
        self._session.execute(stmt)
        self._session.flush()
