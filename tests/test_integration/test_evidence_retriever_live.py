from __future__ import annotations

import os

import pytest
from sqlalchemy.orm import Session

from academicflow.processing.embeddings import embed_text, embed_texts
from academicflow.processing.evidence_retriever import EvidenceRetriever
from academicflow.storage.models import Topic
from academicflow.storage.repositories import ChunkRepository, PaperRepository

pytestmark = pytest.mark.integration


RELEVANT = [
    "We evaluate large language models on the GLUE benchmark, "
    "reporting accuracy and F1.",
    "Holistic evaluation of language models requires measuring "
    "helpfulness, harmlessness, and calibration.",
    "Benchmarks like MMLU test broad academic knowledge across 57 subjects for LLMs.",
    "Human preference judgments remain the gold standard for "
    "evaluating open-ended LLM outputs.",
]
DISTRACTORS = [
    "Tomato plants thrive in well-drained soil with consistent moisture and full sun.",
    "The Andean condor has one of the largest wingspans of any living bird.",
    "Renaissance Florence was a hub of banking, art patronage, and political intrigue.",
    "Bridge fatigue cracks propagate under repeated tensile stress over decades.",
    "Glaciers in Patagonia have retreated significantly over the past century.",
    "Espresso extraction time, grind size, and water temperature "
    "interact non-linearly.",
]


@pytest.fixture(autouse=True)
def _require_gemini() -> None:
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
        pytest.skip("GEMINI_API_KEY not set; embeddings need Gemini")


def test_embed_ten_chunks_retrieve_top_three_relevant(db_session: Session) -> None:
    topic = Topic(name="retrieval-smoke", keywords=["llm", "evaluation"])
    db_session.add(topic)
    db_session.flush()

    paper = PaperRepository(db_session).save(
        topic_id=topic.id,
        arxiv_id="9999.00001",
        title="Retrieval Smoke Paper",
        authors=["Test Author"],
    )

    sentences = RELEVANT + DISTRACTORS
    assert len(sentences) == 10
    vectors = embed_texts(sentences)
    assert len(vectors) == 10
    assert all(len(v) == 768 for v in vectors)

    ChunkRepository(db_session).save_many(paper.id, sentences, vectors)

    retriever = EvidenceRetriever(ChunkRepository(db_session), embed_fn=embed_text)
    hits = retriever.retrieve(
        "How do we evaluate large language models on standard benchmarks?",
        topic_id=topic.id,
        limit=3,
    )

    assert len(hits) == 3
    top_contents = {h.content for h in hits}
    assert top_contents.issubset(set(RELEVANT)), (
        f"top-3 includes a distractor: {top_contents - set(RELEVANT)}"
    )
    sims = [h.similarity for h in hits]
    assert sims == sorted(sims, reverse=True)
    assert sims[0] > 0.4, f"top hit similarity unexpectedly low: {sims[0]}"
