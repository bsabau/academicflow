import pytest
from sqlalchemy.orm import Session

from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import Paper, Topic
from academicflow.storage.repositories import (
    PaperTopicRepository,
    SynthesisRepository,
)


def _topic_and_paper(
    session: Session, topic_name: str = "T", arxiv_id: str = "a.1"
) -> tuple[Topic, Paper]:
    topic = Topic(name=topic_name, keywords=[])
    session.add(topic)
    session.flush()
    paper = Paper(arxiv_id=arxiv_id, title="x", authors=[])
    session.add(paper)
    session.flush()
    PaperTopicRepository(session).attach(paper.id, topic.id)
    return topic, paper


def _make_paper(session: Session, arxiv_id: str) -> Paper:
    paper = Paper(arxiv_id=arxiv_id, title=arxiv_id, authors=[])
    session.add(paper)
    session.flush()
    return paper


def test_upsert_persists_entry(db_session: Session) -> None:
    _, paper = _topic_and_paper(db_session)
    repo = SynthesisRepository(db_session)

    entry = repo.upsert_for_paper(
        paper_id=paper.id,
        methodology="m",
        findings="f",
        limitations="l",
        confidence_score=0.85,
    )

    assert entry.id is not None
    assert entry.findings == "f"
    assert entry.confidence_score == pytest.approx(0.85)


def test_upsert_replaces_existing_row_for_paper(db_session: Session) -> None:
    _, paper = _topic_and_paper(db_session)
    repo = SynthesisRepository(db_session)

    first = repo.upsert_for_paper(paper.id, "m1", "f1", "l1", 0.5)
    again = repo.upsert_for_paper(paper.id, "m2", "f2", "l2", 0.9)

    assert again.id == first.id
    assert again.findings == "f2"
    assert again.confidence_score == pytest.approx(0.9)


def test_get_by_topic_filters_by_attachment(db_session: Session) -> None:
    topic_a, paper_a = _topic_and_paper(db_session, "A", "a.1")
    topic_b, paper_b = _topic_and_paper(db_session, "B", "b.1")
    repo = SynthesisRepository(db_session)
    e_a = repo.upsert_for_paper(paper_a.id, "m", "f-a", "l", 0.9)
    repo.upsert_for_paper(paper_b.id, "m", "f-b", "l", 0.5)

    result = repo.get_by_topic(topic_a.id)

    assert [e.id for e in result] == [e_a.id]


def test_get_by_topic_empty(db_session: Session) -> None:
    repo = SynthesisRepository(db_session)
    assert repo.get_by_topic(999) == []


def test_get_by_topic_only_verified_reads_paper_topics(db_session: Session) -> None:
    topic, paper = _topic_and_paper(db_session)
    repo = SynthesisRepository(db_session)
    pt_repo = PaperTopicRepository(db_session)
    e = repo.upsert_for_paper(paper.id, "m", "f", "l", 0.9)

    assert [r.id for r in repo.get_by_topic(topic.id, only_verified=True)] == []

    pt_repo.set_verified(paper.id, topic.id, True)

    assert [r.id for r in repo.get_by_topic(topic.id, only_verified=True)] == [e.id]


def test_update_fields_overwrites_no_verification_side_effect(
    db_session: Session,
) -> None:
    topic, paper = _topic_and_paper(db_session)
    repo = SynthesisRepository(db_session)
    entry = repo.upsert_for_paper(paper.id, "m", "f", "l", 0.5)

    updated = repo.update_fields(entry.id, "M2", "F2", None)

    assert updated.methodology == "M2"
    assert updated.findings == "F2"
    assert updated.limitations is None
    pt_repo = PaperTopicRepository(db_session)
    assert pt_repo.is_attached(paper.id, topic.id) is True


def _vec(axis: int, dim: int = 768) -> list[float]:
    v = [0.0] * dim
    v[axis] = 1.0
    return v


def test_find_similar_never_crosses_topics(db_session: Session) -> None:
    topic_a, paper_a = _topic_and_paper(db_session, "physics", "p.1")
    topic_b, paper_b = _topic_and_paper(db_session, "biology", "b.1")
    repo = SynthesisRepository(db_session)

    in_topic = repo.upsert_for_paper(paper_a.id, "m", "f-in", "l", 0.9)
    repo.update_embedding(in_topic.id, _vec(0))

    out_topic = repo.upsert_for_paper(paper_b.id, "m", "f-out", "l", 0.9)
    repo.update_embedding(out_topic.id, _vec(0))

    matches = repo.find_similar(
        embedding=_vec(0),
        topic_id=topic_a.id,
        threshold=0.5,
        exclude_id=in_topic.id,
    )
    assert matches == [], "cross-topic match leaked through"


def test_find_similar_surfaces_paper_via_m2m_attachment(db_session: Session) -> None:
    topic_a, paper_a = _topic_and_paper(db_session, "first", "shared.1")
    topic_b = Topic(name="second", keywords=[])
    db_session.add(topic_b)
    db_session.flush()
    pt_repo = PaperTopicRepository(db_session)
    pt_repo.attach(paper_a.id, topic_b.id)

    repo = SynthesisRepository(db_session)
    e = repo.upsert_for_paper(paper_a.id, "m", "f", "l", 0.9)
    repo.update_embedding(e.id, _vec(0))

    matches_b = repo.find_similar(_vec(0), topic_b.id, threshold=0.5)
    assert {m.id for m, _ in matches_b} == {e.id}


def test_find_similar_respects_threshold_and_exclude(db_session: Session) -> None:
    topic, paper_a = _topic_and_paper(db_session, "T", "a.1")
    paper_b = _make_paper(db_session, "a.2")
    PaperTopicRepository(db_session).attach(paper_b.id, topic.id)
    repo = SynthesisRepository(db_session)

    e_same = repo.upsert_for_paper(paper_a.id, "m", "f1", "l", 0.9)
    repo.update_embedding(e_same.id, _vec(0))

    e_orth = repo.upsert_for_paper(paper_b.id, "m", "f2", "l", 0.9)
    repo.update_embedding(e_orth.id, _vec(1))

    high = repo.find_similar(_vec(0), topic.id, threshold=0.5, exclude_id=e_same.id)
    assert high == [], "orthogonal should fall below 0.5"

    excluded_self = repo.find_similar(_vec(0), topic.id, threshold=0.5)
    assert {e.id for e, _ in excluded_self} == {e_same.id}, (
        "self should be returned only when not excluded"
    )


def test_update_embedding_missing_raises(db_session: Session) -> None:
    repo = SynthesisRepository(db_session)
    with pytest.raises(RowNotFound):
        repo.update_embedding(99999, [0.0] * 768)
