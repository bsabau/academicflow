from __future__ import annotations

from sqlalchemy import Row, delete, select
from sqlalchemy.orm import Session

from academicflow.storage.models import Chunk, PaperTopic


class ChunkRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save_many(
        self,
        paper_id: int,
        contents: list[str],
        embeddings: list[list[float]],
        section_names: list[str | None] | None = None,
    ) -> list[Chunk]:
        if len(contents) != len(embeddings):
            raise ValueError(
                f"contents ({len(contents)}) and embeddings ({len(embeddings)}) "
                "length mismatch"
            )
        if section_names is not None and len(section_names) != len(contents):
            raise ValueError(
                f"section_names ({len(section_names)}) and "
                f"contents ({len(contents)}) length mismatch"
            )
        if not contents:
            return []
        if section_names is None:
            section_names = [None] * len(contents)
        rows = [
            Chunk(
                paper_id=paper_id,
                chunk_index=i,
                content=c,
                embedding=e,
                section_name=s,
            )
            for i, (c, e, s) in enumerate(
                zip(contents, embeddings, section_names, strict=True)
            )
        ]
        self._session.add_all(rows)
        self._session.flush()
        return rows

    def get_by_paper(self, paper_id: int) -> list[Chunk]:
        stmt = (
            select(Chunk).where(Chunk.paper_id == paper_id).order_by(Chunk.chunk_index)
        )
        return list(self._session.scalars(stmt))

    def delete_by_paper(self, paper_id: int) -> int:
        result = self._session.execute(delete(Chunk).where(Chunk.paper_id == paper_id))
        self._session.flush()
        return result.rowcount or 0  # type: ignore[attr-defined]

    def find_similar(
        self,
        embedding: list[float],
        topic_id: int,
        limit: int = 5,
    ) -> list[tuple[Chunk, float]]:
        similarity = (1 - Chunk.embedding.cosine_distance(embedding)).label(
            "similarity"
        )
        stmt = (
            select(Chunk, similarity)
            .join(PaperTopic, PaperTopic.paper_id == Chunk.paper_id)
            .where(PaperTopic.topic_id == topic_id)
            .where(Chunk.embedding.is_not(None))
            .order_by(similarity.desc())
            .limit(limit)
        )
        rows: list[Row] = list(self._session.execute(stmt))
        return [(row[0], float(row[1])) for row in rows]
