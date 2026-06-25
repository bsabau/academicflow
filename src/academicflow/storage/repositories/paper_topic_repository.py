from __future__ import annotations

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import PaperTopic


class PaperTopicRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def attach(self, paper_id: int, topic_id: int) -> None:
        stmt = (
            pg_insert(PaperTopic)
            .values(paper_id=paper_id, topic_id=topic_id)
            .on_conflict_do_nothing(index_elements=["paper_id", "topic_id"])
        )
        self._session.execute(stmt)
        self._session.flush()

    def detach(self, paper_id: int, topic_id: int) -> None:
        result = self._session.execute(
            delete(PaperTopic).where(
                PaperTopic.paper_id == paper_id,
                PaperTopic.topic_id == topic_id,
            )
        )
        if not int(result.rowcount or 0):  # type: ignore[attr-defined]
            raise RowNotFound(f"Paper {paper_id} is not attached to topic {topic_id}")
        self._session.flush()

    def is_attached(self, paper_id: int, topic_id: int) -> bool:
        stmt = select(PaperTopic.paper_id).where(
            PaperTopic.paper_id == paper_id,
            PaperTopic.topic_id == topic_id,
        )
        return self._session.scalar(stmt) is not None

    def list_paper_ids_for_topic(self, topic_id: int) -> list[int]:
        stmt = select(PaperTopic.paper_id).where(PaperTopic.topic_id == topic_id)
        return list(self._session.scalars(stmt))

    def list_topic_ids_for_paper(self, paper_id: int) -> list[int]:
        stmt = select(PaperTopic.topic_id).where(PaperTopic.paper_id == paper_id)
        return list(self._session.scalars(stmt))

    def set_verified(self, paper_id: int, topic_id: int, verified: bool) -> None:
        row = self._session.get(PaperTopic, (paper_id, topic_id))
        if row is None:
            raise RowNotFound(f"Paper {paper_id} is not attached to topic {topic_id}")
        row.is_human_verified = verified
        self._session.flush()

    def bulk_set_verified(
        self, topic_id: int, paper_ids: list[int], verified: bool
    ) -> int:
        if not paper_ids:
            return 0
        stmt = (
            update(PaperTopic)
            .where(PaperTopic.topic_id == topic_id)
            .where(PaperTopic.paper_id.in_(paper_ids))
            .values(is_human_verified=verified)
        )
        result = self._session.execute(stmt)
        updated = int(result.rowcount or 0)  # type: ignore[attr-defined]
        expected = len(set(paper_ids))
        if updated < expected:
            raise RowNotFound(
                f"{expected - updated} of {expected} papers are not attached "
                f"to topic {topic_id}"
            )
        self._session.flush()
        return updated
