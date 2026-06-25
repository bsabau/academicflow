from __future__ import annotations

import os

import pytest
from sqlalchemy.orm import Session

from academicflow.processing.agents.contradiction_agent import ContradictionAgent
from academicflow.processing.embeddings import embed_text
from academicflow.processing.skills.contradiction_skill import ContradictionSkill
from academicflow.storage.models import Paper, SynthesisEntry, Topic
from academicflow.storage.repositories import (
    ContradictionRepository,
    PaperRepository,
    SynthesisRepository,
)

pytestmark = pytest.mark.integration


FINDING_A = (
    "On the GLUE benchmark, method X achieves 85.4 average accuracy, "
    "significantly above the BERT-base baseline of 78.2."
)
FINDING_B = (
    "On the GLUE benchmark, method X performs no better than the BERT-base "
    "baseline, with accuracy effectively at chance."
)


@pytest.fixture(scope="module", autouse=True)
def _require_backends() -> None:
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
        pytest.skip(
            "GEMINI_API_KEY not set; embeddings + ContradictionSkill need Gemini"
        )


def test_contradiction_agent_flags_seeded_pair(db_session: Session) -> None:
    topic = Topic(name="contradiction-live", keywords=["llm", "benchmark"])
    db_session.add(topic)
    db_session.flush()

    pa = Paper(topic_id=topic.id, arxiv_id="live.a", title="Paper A", authors=[])
    pb = Paper(topic_id=topic.id, arxiv_id="live.b", title="Paper B", authors=[])
    db_session.add_all([pa, pb])
    db_session.flush()

    syn_repo = SynthesisRepository(db_session)
    entry_a = syn_repo.save(
        paper_id=pa.id,
        topic_id=topic.id,
        methodology="Run method X on GLUE.",
        findings=FINDING_A,
        limitations="Reader-identified: single seed.",
        confidence_score=0.9,
    )
    entry_b = syn_repo.save(
        paper_id=pb.id,
        topic_id=topic.id,
        methodology="Run method X on GLUE.",
        findings=FINDING_B,
        limitations="None stated.",
        confidence_score=0.9,
    )

    vec_a = embed_text(FINDING_A)
    vec_b = embed_text(FINDING_B)
    assert len(vec_a) == 768 and len(vec_b) == 768
    syn_repo.update_embedding(entry_a.id, vec_a)
    syn_repo.update_embedding(entry_b.id, vec_b)

    candidates = syn_repo.find_similar(
        embedding=vec_a, topic_id=topic.id, threshold=0.85, exclude_id=entry_a.id
    )
    assert len(candidates) >= 1, (
        "expected entry_b to be a similarity candidate for entry_a "
        "(same domain, opposite verdict). adjust threshold or seed text if this fires."
    )

    con_repo = ContradictionRepository(db_session)
    agent = ContradictionAgent(
        contradiction_skill=ContradictionSkill(),
        synthesis_repo=syn_repo,
        contradiction_repo=con_repo,
        paper_repo=PaperRepository(db_session),
        similarity_threshold=0.85,
    )

    refreshed = db_session.get(SynthesisEntry, entry_a.id)
    assert refreshed is not None
    result = agent.run(refreshed)

    assert result.candidates_found >= 1
    assert any(p.other_entry_id == entry_b.id for p in result.pairs)

    flagged = [p for p in result.pairs if p.arbitration.is_contradiction]
    assert flagged, (
        "ContradictionSkill returned is_contradiction=False for what should be a "
        "clear contradiction (GLUE accuracy 85.4 vs chance). prompt may need tuning. "
        f"verdicts: {
            [
                (p.arbitration.is_contradiction, p.arbitration.description)
                for p in result.pairs
            ]
        }"
    )

    persisted = con_repo.get_by_topic(topic.id)
    assert len(persisted) == len(flagged)
