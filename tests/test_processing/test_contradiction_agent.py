from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from academicflow.processing.agents.contradiction_agent import ContradictionAgent
from academicflow.processing.skills.contradiction_skill import ContradictionResult
from academicflow.storage.models import Paper, SynthesisEntry, Topic
from academicflow.storage.repositories import (
    ContradictionRepository,
    PaperRepository,
    PaperTopicRepository,
    SynthesisRepository,
)


def _orthogonal_vec(n: int = 768, hot: int = 0) -> list[float]:
    v = [0.0] * n
    v[hot] = 1.0
    return v


def _seed(
    db_session: Session, findings_pairs: list[tuple[str, list[float]]]
) -> tuple[Topic, list[Paper], list[int]]:
    topic = Topic(name="X", keywords=[])
    db_session.add(topic)
    db_session.flush()

    syn_repo = SynthesisRepository(db_session)
    pt_repo = PaperTopicRepository(db_session)
    papers: list[Paper] = []
    entry_ids: list[int] = []
    for i, (findings, embedding) in enumerate(findings_pairs):
        paper = Paper(arxiv_id=f"p.{i}", title=f"P{i}", authors=[])
        db_session.add(paper)
        db_session.flush()
        pt_repo.attach(paper.id, topic.id)
        papers.append(paper)
        entry = syn_repo.upsert_for_paper(
            paper_id=paper.id,
            methodology="m",
            findings=findings,
            limitations="l",
            confidence_score=0.9,
        )
        syn_repo.update_embedding(entry.id, embedding)
        entry_ids.append(entry.id)
    return topic, papers, entry_ids


def test_finds_no_candidates_when_nothing_similar(db_session: Session) -> None:
    topic, _, ids = _seed(
        db_session,
        [
            ("Method X helps", _orthogonal_vec(hot=0)),
            ("Method X hurts", _orthogonal_vec(hot=500)),
        ],
    )
    new_entry = db_session.get(SynthesisEntry, ids[0])

    skill = MagicMock()
    agent = ContradictionAgent(
        contradiction_skill=skill,
        synthesis_repo=SynthesisRepository(db_session),
        contradiction_repo=ContradictionRepository(db_session),
        paper_repo=PaperRepository(db_session),
        embed_fn=lambda _t: _orthogonal_vec(hot=0),
        similarity_threshold=0.85,
    )

    result = agent.run(new_entry, topic_id=topic.id)

    assert result.candidates_found == 0
    assert result.pairs == []
    skill.arbitrate.assert_not_called()


def test_flags_contradiction_when_skill_says_yes(db_session: Session) -> None:
    vec = _orthogonal_vec(hot=10)
    topic, papers, ids = _seed(
        db_session,
        [
            ("Method X improves accuracy by +5 pts on A.", vec),
            ("Method X shows no improvement on A.", vec),
        ],
    )
    entry_a_id, entry_b_id = ids
    new_entry = db_session.get(SynthesisEntry, entry_a_id)

    skill = MagicMock()
    skill.arbitrate.return_value = ContradictionResult(
        is_contradiction=True,
        description="A says +5, B says zero, same benchmark.",
        confidence=0.9,
    )
    syn_repo = SynthesisRepository(db_session)
    con_repo = ContradictionRepository(db_session)
    agent = ContradictionAgent(
        contradiction_skill=skill,
        synthesis_repo=syn_repo,
        contradiction_repo=con_repo,
        paper_repo=PaperRepository(db_session),
        embed_fn=lambda _t: vec,
        similarity_threshold=0.85,
    )

    result = agent.run(new_entry, topic_id=topic.id)

    assert result.candidates_found == 1
    assert len(result.pairs) == 1
    pair = result.pairs[0]
    assert pair.other_entry_id == entry_b_id
    assert pair.similarity == pytest.approx(1.0, abs=1e-3)
    assert pair.arbitration.is_contradiction is True
    assert pair.saved_contradiction_id is not None
    skill.arbitrate.assert_called_once()

    persisted = con_repo.get_by_topic(topic.id)
    assert len(persisted) == 1
    assert persisted[0].is_confirmed is None
    assert persisted[0].similarity_score == pytest.approx(1.0, abs=1e-3)


def test_does_not_save_when_skill_says_compatible(db_session: Session) -> None:
    vec = _orthogonal_vec(hot=20)
    topic, _, ids = _seed(
        db_session,
        [
            ("On dataset A, method X wins.", vec),
            ("On dataset B (different conditions), method X has no effect.", vec),
        ],
    )
    new_entry = db_session.get(SynthesisEntry, ids[0])

    skill = MagicMock()
    skill.arbitrate.return_value = ContradictionResult(
        is_contradiction=False,
        description="Different datasets — findings are compatible.",
        confidence=0.7,
    )
    con_repo = ContradictionRepository(db_session)
    agent = ContradictionAgent(
        contradiction_skill=skill,
        synthesis_repo=SynthesisRepository(db_session),
        contradiction_repo=con_repo,
        paper_repo=PaperRepository(db_session),
        embed_fn=lambda _t: vec,
        similarity_threshold=0.85,
    )

    result = agent.run(new_entry, topic_id=topic.id)

    assert result.candidates_found == 1
    assert len(result.pairs) == 1
    assert result.pairs[0].arbitration.is_contradiction is False
    assert result.pairs[0].saved_contradiction_id is None
    assert con_repo.get_by_topic(topic.id) == []


def test_does_not_compare_entry_against_itself_or_same_paper(
    db_session: Session,
) -> None:
    vec = _orthogonal_vec(hot=30)
    topic = Topic(name="X", keywords=[])
    db_session.add(topic)
    db_session.flush()
    paper = Paper(arxiv_id="solo.1", title="P", authors=[])
    db_session.add(paper)
    db_session.flush()
    PaperTopicRepository(db_session).attach(paper.id, topic.id)

    syn_repo = SynthesisRepository(db_session)
    entry = syn_repo.upsert_for_paper(paper.id, "m", "X improves by 5%", "l", 0.9)
    syn_repo.update_embedding(entry.id, vec)

    skill = MagicMock()
    agent = ContradictionAgent(
        contradiction_skill=skill,
        synthesis_repo=syn_repo,
        contradiction_repo=ContradictionRepository(db_session),
        paper_repo=PaperRepository(db_session),
        embed_fn=lambda _t: vec,
        similarity_threshold=0.5,
    )

    result = agent.run(db_session.get(SynthesisEntry, entry.id), topic_id=topic.id)

    assert result.candidates_found == 0
    skill.arbitrate.assert_not_called()


def test_passes_paper_id_to_find_similar_as_exclude(db_session: Session) -> None:
    vec = _orthogonal_vec(hot=40)
    topic = Topic(name="X", keywords=[])
    db_session.add(topic)
    db_session.flush()
    paper = Paper(arxiv_id="ver.1", title="P", authors=[])
    db_session.add(paper)
    db_session.flush()
    PaperTopicRepository(db_session).attach(paper.id, topic.id)

    syn_repo = SynthesisRepository(db_session)
    entry = syn_repo.upsert_for_paper(paper.id, "m", "claim", "l", 0.9)
    syn_repo.update_embedding(entry.id, vec)

    captured: dict[str, object] = {}
    original_find_similar = syn_repo.find_similar

    def spy_find_similar(**kw):
        captured.update(kw)
        return original_find_similar(**kw)

    syn_repo.find_similar = spy_find_similar  # type: ignore[assignment]

    skill = MagicMock()
    agent = ContradictionAgent(
        contradiction_skill=skill,
        synthesis_repo=syn_repo,
        contradiction_repo=ContradictionRepository(db_session),
        paper_repo=PaperRepository(db_session),
        embed_fn=lambda _t: vec,
        similarity_threshold=0.5,
    )
    agent.run(db_session.get(SynthesisEntry, entry.id), topic_id=topic.id)

    assert captured["exclude_paper_ids"] == [paper.id]
    assert captured["exclude_id"] == entry.id


def test_computes_embedding_when_missing(db_session: Session) -> None:
    topic = Topic(name="X", keywords=[])
    db_session.add(topic)
    db_session.flush()
    paper = Paper(arxiv_id="p.1", title="P", authors=[])
    db_session.add(paper)
    db_session.flush()
    PaperTopicRepository(db_session).attach(paper.id, topic.id)
    syn_repo = SynthesisRepository(db_session)
    entry = syn_repo.upsert_for_paper(
        paper_id=paper.id,
        methodology="m",
        findings="something",
        limitations="l",
        confidence_score=0.9,
    )

    embed_called: list[str] = []

    def fake_embed(text: str) -> list[float]:
        embed_called.append(text)
        return _orthogonal_vec(hot=42)

    skill = MagicMock()
    agent = ContradictionAgent(
        contradiction_skill=skill,
        synthesis_repo=syn_repo,
        contradiction_repo=ContradictionRepository(db_session),
        paper_repo=PaperRepository(db_session),
        embed_fn=fake_embed,
    )

    agent.run(entry, topic_id=topic.id)

    assert embed_called == ["something"]
    db_session.refresh(entry)
    assert entry.finding_embedding is not None
    assert len(entry.finding_embedding) == 768
