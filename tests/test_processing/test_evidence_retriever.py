from __future__ import annotations

from sqlalchemy.orm import Session

from academicflow.processing.evidence_retriever import EvidenceRetriever
from academicflow.storage.models import EMBEDDING_DIM, Topic
from academicflow.storage.repositories import (
    ChunkRepository,
    PaperRepository,
    PaperTopicRepository,
    TopicRepository,
)


def _unit_vec(axis: int) -> list[float]:
    v = [0.0] * EMBEDDING_DIM
    v[axis] = 1.0
    return v


def test_retrieve_ranks_by_cosine_similarity(
    db_session: Session, seeded_topic: Topic
) -> None:
    paper = PaperRepository(db_session).save(
        arxiv_id="2401.10001",
        title="P1",
        authors=["A"],
    )
    PaperTopicRepository(db_session).attach(paper.id, seeded_topic.id)
    repo = ChunkRepository(db_session)
    diag = _unit_vec(0)
    diag[1] = 1.0
    repo.save_many(
        paper.id,
        contents=["perfect", "diagonal", "orthogonal"],
        embeddings=[_unit_vec(0), diag, _unit_vec(1)],
    )

    retriever = EvidenceRetriever(repo, embed_fn=lambda q: _unit_vec(0))
    hits = retriever.retrieve("anything", seeded_topic.id, limit=3)

    assert [h.content for h in hits] == ["perfect", "diagonal", "orthogonal"]
    assert hits[0].similarity > hits[1].similarity > hits[2].similarity


def test_retrieve_filters_by_topic(db_session: Session, seeded_topic: Topic) -> None:
    other_topic = TopicRepository(db_session).create("Other", ["other"])
    p_in = PaperRepository(db_session).save(
        arxiv_id="2401.10002", title="in", authors=["A"]
    )
    PaperTopicRepository(db_session).attach(p_in.id, seeded_topic.id)
    p_out = PaperRepository(db_session).save(
        arxiv_id="2401.10003", title="out", authors=["A"]
    )
    PaperTopicRepository(db_session).attach(p_out.id, other_topic.id)
    repo = ChunkRepository(db_session)
    repo.save_many(p_in.id, ["in-topic"], [_unit_vec(0)])
    repo.save_many(p_out.id, ["out-of-topic"], [_unit_vec(0)])

    retriever = EvidenceRetriever(repo, embed_fn=lambda q: _unit_vec(0))
    hits = retriever.retrieve("q", seeded_topic.id, limit=5)

    assert [h.content for h in hits] == ["in-topic"]


def test_retrieve_empty_query_returns_nothing(
    db_session: Session, seeded_topic: Topic
) -> None:
    retriever = EvidenceRetriever(
        ChunkRepository(db_session), embed_fn=lambda q: _unit_vec(0)
    )
    assert retriever.retrieve("   ", seeded_topic.id) == []
