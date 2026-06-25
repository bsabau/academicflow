from __future__ import annotations

from sqlalchemy import and_, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import Contradiction


class ContradictionRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(
        self,
        paper_a_id: int,
        paper_b_id: int,
        topic_id: int,
        description: str | None,
        similarity_score: float | None,
        detection_method: str | None = "embedding+llm",
    ) -> Contradiction:
        stmt = (
            pg_insert(Contradiction)
            .values(
                paper_a_id=paper_a_id,
                paper_b_id=paper_b_id,
                topic_id=topic_id,
                description=description,
                similarity_score=similarity_score,
                detection_method=detection_method,
            )
            .on_conflict_do_nothing(
                index_elements=[
                    func.least(Contradiction.paper_a_id, Contradiction.paper_b_id),
                    func.greatest(Contradiction.paper_a_id, Contradiction.paper_b_id),
                    Contradiction.topic_id,
                ]
            )
            .returning(Contradiction.id)
        )
        inserted_id = self._session.scalar(stmt)
        if inserted_id is not None:
            self._session.flush()
            created = self._session.get(Contradiction, inserted_id)
            assert created is not None
            return created

        existing = self._session.scalar(
            select(Contradiction).where(
                Contradiction.topic_id == topic_id,
                or_(
                    and_(
                        Contradiction.paper_a_id == paper_a_id,
                        Contradiction.paper_b_id == paper_b_id,
                    ),
                    and_(
                        Contradiction.paper_a_id == paper_b_id,
                        Contradiction.paper_b_id == paper_a_id,
                    ),
                ),
            )
        )
        assert existing is not None
        return existing

    def get_by_topic(self, topic_id: int) -> list[Contradiction]:
        stmt = (
            select(Contradiction)
            .where(Contradiction.topic_id == topic_id)
            .order_by(Contradiction.id)
        )
        return list(self._session.scalars(stmt))

    def confirm(self, contradiction_id: int) -> Contradiction:
        return self._set_confirmed(contradiction_id, True)

    def dismiss(self, contradiction_id: int) -> Contradiction:
        return self._set_confirmed(contradiction_id, False)

    def _set_confirmed(self, contradiction_id: int, value: bool) -> Contradiction:
        contradiction = self._session.get(Contradiction, contradiction_id)
        if contradiction is None:
            raise RowNotFound(f"Contradiction {contradiction_id} not found")
        contradiction.is_confirmed = value
        self._session.flush()
        return contradiction
