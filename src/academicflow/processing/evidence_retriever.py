from __future__ import annotations

from pydantic import BaseModel

from academicflow.processing.embeddings import EmbedFn, embed_text
from academicflow.storage.repositories.chunk_repository import ChunkRepository


class EvidenceHit(BaseModel):
    chunk_id: int
    paper_id: int
    chunk_index: int
    content: str
    similarity: float


class EvidenceRetriever:
    def __init__(
        self,
        chunk_repo: ChunkRepository,
        embed_fn: EmbedFn = embed_text,
    ) -> None:
        self._repo = chunk_repo
        self._embed = embed_fn

    def retrieve(
        self,
        query: str,
        topic_id: int,
        limit: int = 5,
    ) -> list[EvidenceHit]:
        if not query.strip():
            return []
        vec = self._embed(query)
        results = self._repo.find_similar(embedding=vec, topic_id=topic_id, limit=limit)
        return [
            EvidenceHit(
                chunk_id=chunk.id,
                paper_id=chunk.paper_id,
                chunk_index=chunk.chunk_index,
                content=chunk.content,
                similarity=sim,
            )
            for chunk, sim in results
        ]
