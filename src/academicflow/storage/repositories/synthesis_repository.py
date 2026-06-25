from __future__ import annotations

from sqlalchemy import Row, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import Paper, PaperTopic, SynthesisEntry


class SynthesisRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert_for_paper(
        self,
        paper_id: int,
        methodology: str | None,
        findings: str | None,
        limitations: str | None,
        confidence_score: float | None,
    ) -> SynthesisEntry:
        values = {
            "methodology": methodology,
            "findings": findings,
            "limitations": limitations,
            "confidence_score": confidence_score,
        }
        stmt = (
            pg_insert(SynthesisEntry)
            .values(paper_id=paper_id, **values)
            .on_conflict_do_update(index_elements=["paper_id"], set_=values)
            .returning(SynthesisEntry)
        )
        entry = self._session.scalars(
            stmt, execution_options={"populate_existing": True}
        ).one()
        self._session.flush()
        return entry

    def get_by_paper_id(self, paper_id: int) -> SynthesisEntry | None:
        return self._session.scalar(
            select(SynthesisEntry).where(SynthesisEntry.paper_id == paper_id)
        )

    def get_by_id(self, entry_id: int) -> SynthesisEntry | None:
        return self._session.get(SynthesisEntry, entry_id)

    def get_by_topic(
        self, topic_id: int, only_verified: bool = False
    ) -> list[SynthesisEntry]:
        stmt = (
            select(SynthesisEntry)
            .join(PaperTopic, PaperTopic.paper_id == SynthesisEntry.paper_id)
            .where(PaperTopic.topic_id == topic_id)
            .order_by(SynthesisEntry.id)
        )
        if only_verified:
            stmt = stmt.where(PaperTopic.is_human_verified.is_(True))
        return list(self._session.scalars(stmt))

    def update_fields(
        self,
        entry_id: int,
        methodology: str | None,
        findings: str | None,
        limitations: str | None,
    ) -> SynthesisEntry:
        entry = self._session.get(SynthesisEntry, entry_id)
        if entry is None:
            raise RowNotFound(f"SynthesisEntry {entry_id} not found")
        entry.methodology = methodology
        entry.findings = findings
        entry.limitations = limitations
        self._session.flush()
        return entry

    def update_embedding(self, entry_id: int, embedding: list[float]) -> SynthesisEntry:
        entry = self._session.get(SynthesisEntry, entry_id)
        if entry is None:
            raise RowNotFound(f"SynthesisEntry {entry_id} not found")
        entry.finding_embedding = embedding
        self._session.flush()
        return entry

    def find_similar(
        self,
        embedding: list[float],
        topic_id: int,
        threshold: float = 0.85,
        exclude_id: int | None = None,
        exclude_paper_ids: list[int] | None = None,
        limit: int = 10,
    ) -> list[tuple[SynthesisEntry, float]]:
        similarity = (
            1 - SynthesisEntry.finding_embedding.cosine_distance(embedding)
        ).label("similarity")
        stmt = (
            select(SynthesisEntry, similarity)
            .join(Paper, Paper.id == SynthesisEntry.paper_id)
            .join(PaperTopic, PaperTopic.paper_id == Paper.id)
            .where(PaperTopic.topic_id == topic_id)
            .where(SynthesisEntry.finding_embedding.is_not(None))
            .where(similarity > threshold)
            .order_by(similarity.desc())
            .limit(limit)
        )
        if exclude_id is not None:
            stmt = stmt.where(SynthesisEntry.id != exclude_id)
        if exclude_paper_ids:
            stmt = stmt.where(SynthesisEntry.paper_id.not_in(exclude_paper_ids))
        rows: list[Row] = list(self._session.execute(stmt))
        return [(row[0], float(row[1])) for row in rows]
