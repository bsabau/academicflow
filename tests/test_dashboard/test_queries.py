from sqlalchemy.orm import Session

from academicflow.dashboard.queries import (
    contradictions_for_paper,
    get_paper_detail,
    list_all_topic_stats,
    list_matrix_rows,
    list_pipeline_runs,
    list_review_picker_papers,
    list_synthesis_matrix_papers,
    top_evidence_chunks,
)
from academicflow.storage.enums import PipelineStatus
from academicflow.storage.models import EMBEDDING_DIM, Paper, Topic
from academicflow.storage.repositories import (
    ChunkRepository,
    ContradictionRepository,
    PaperRepository,
    PaperTopicRepository,
    PipelineRunRepository,
    SynthesisRepository,
)


def _unit_vec(axis: int = 0) -> list[float]:
    v = [0.0] * EMBEDDING_DIM
    v[axis] = 1.0
    return v


def _paper_attached(
    session: Session, topic: Topic, arxiv_id: str, title: str, authors: list[str]
) -> Paper:
    paper = PaperRepository(session).save(
        arxiv_id=arxiv_id, title=title, authors=authors
    )
    PaperTopicRepository(session).attach(paper.id, topic.id)
    return paper


def test_topic_stats_counts_papers_synthesis_contradictions(
    db_session: Session, seeded_topic: Topic
) -> None:
    syn_repo = SynthesisRepository(db_session)
    con_repo = ContradictionRepository(db_session)
    a = _paper_attached(db_session, seeded_topic, "1.1", "A", ["x"])
    b = _paper_attached(db_session, seeded_topic, "1.2", "B", ["x"])
    syn_repo.upsert_for_paper(a.id, "m", "fa", "l", 0.9)
    syn_repo.upsert_for_paper(b.id, "m", "fb", "l", 0.8)
    con_repo.save(a.id, b.id, seeded_topic.id, "they disagree", 0.92)

    all_stats = list_all_topic_stats(db_session)

    stats = next(t for t in all_stats if t.topic_id == seeded_topic.id)
    assert stats.paper_count == 2
    assert stats.synthesis_count == 2
    assert stats.contradiction_count == 1


def test_list_all_topic_stats_empty_database(db_session: Session) -> None:
    assert list_all_topic_stats(db_session) == []


def test_get_paper_detail_returns_dto_safe_after_session_close(
    db_session: Session, seeded_topic: Topic
) -> None:
    paper = _paper_attached(
        db_session, seeded_topic, "pd.1", "Detail Paper", ["Alice", "Bob"]
    )
    db_session.flush()

    detail = get_paper_detail(db_session, paper.id)

    assert detail is not None
    db_session.close()
    assert detail.title == "Detail Paper"
    assert detail.authors == ["Alice", "Bob"]
    assert detail.arxiv_id == "pd.1"


def test_get_paper_detail_returns_none_for_missing(db_session: Session) -> None:
    assert get_paper_detail(db_session, 99999) is None


def test_list_matrix_rows_includes_paper_metadata_and_contradiction_count(
    db_session: Session, seeded_topic: Topic
) -> None:
    syn_repo = SynthesisRepository(db_session)
    con_repo = ContradictionRepository(db_session)
    a = _paper_attached(db_session, seeded_topic, "m.1", "Paper A", ["X"])
    b = _paper_attached(db_session, seeded_topic, "m.2", "Paper B", ["Y"])
    syn_repo.upsert_for_paper(a.id, "m", "fa", "l", 0.95)
    syn_repo.upsert_for_paper(b.id, None, "fb", None, 0.42)
    con_repo.save(a.id, b.id, seeded_topic.id, "disagree", 0.9)

    rows = list_matrix_rows(db_session, seeded_topic.id)

    assert [r.arxiv_id for r in rows] == ["m.1", "m.2"]
    assert rows[0].title == "Paper A"
    assert rows[0].contradiction_count == 1
    assert rows[1].contradiction_count == 1
    assert rows[1].confidence_score == 0.42


def test_top_evidence_chunks_returns_topic_scoped_ranked(
    db_session: Session, seeded_topic: Topic
) -> None:
    paper = _paper_attached(db_session, seeded_topic, "e.1", "T", [])
    repo = ChunkRepository(db_session)
    on_axis = _unit_vec(0)
    diag = on_axis.copy()
    diag[1] = 1.0
    repo.save_many(paper.id, ["best", "next", "worst"], [on_axis, diag, _unit_vec(1)])

    hits = top_evidence_chunks(db_session, seeded_topic.id, on_axis, limit=3)

    assert [h.content for h in hits] == ["best", "next", "worst"]
    assert hits[0].similarity > hits[1].similarity > hits[2].similarity


def test_contradictions_for_paper_orients_other_side(
    db_session: Session, seeded_topic: Topic
) -> None:
    con_repo = ContradictionRepository(db_session)
    a = _paper_attached(db_session, seeded_topic, "c.1", "A", [])
    b = _paper_attached(db_session, seeded_topic, "c.2", "B", [])
    c = _paper_attached(db_session, seeded_topic, "c.3", "C", [])
    con_repo.save(
        a.id, b.id, seeded_topic.id, "ab", 0.9, detection_method="embedding+llm"
    )
    con_repo.save(c.id, a.id, seeded_topic.id, "ca", 0.88)

    rows = contradictions_for_paper(db_session, seeded_topic.id, a.id)

    assert {r.other_arxiv_id for r in rows} == {"c.2", "c.3"}
    assert {r.detection_method for r in rows} <= {"embedding+llm"}


def test_contradictions_for_paper_scoped_to_topic(
    db_session: Session, seeded_topic: Topic
) -> None:
    other_topic = Topic(name="Other", keywords=["x"])
    db_session.add(other_topic)
    db_session.flush()
    con_repo = ContradictionRepository(db_session)
    shared = _paper_attached(db_session, seeded_topic, "s.1", "Shared", [])
    PaperTopicRepository(db_session).attach(shared.id, other_topic.id)
    here = _paper_attached(db_session, seeded_topic, "s.2", "Here", [])
    elsewhere = _paper_attached(db_session, other_topic, "s.3", "Elsewhere", [])
    con_repo.save(shared.id, here.id, seeded_topic.id, "here", 0.9)
    con_repo.save(shared.id, elsewhere.id, other_topic.id, "elsewhere", 0.9)

    rows = contradictions_for_paper(db_session, seeded_topic.id, shared.id)

    assert {r.other_arxiv_id for r in rows} == {"s.2"}


def test_pipeline_runs_ordered_newest_first(
    db_session: Session, seeded_topic: Topic
) -> None:
    repo = PipelineRunRepository(db_session)
    repo.save(seeded_topic.id, PipelineStatus.SUCCESS, 10, 5)
    repo.save(seeded_topic.id, PipelineStatus.SUCCESS, 12, 8)

    rows = list_pipeline_runs(db_session, seeded_topic.id, limit=10)

    assert len(rows) == 2
    assert rows[0].papers_scanned == 12


def test_list_synthesis_matrix_papers_returns_only_verified(
    db_session: Session, seeded_topic: Topic
) -> None:
    syn_repo = SynthesisRepository(db_session)
    pt_repo = PaperTopicRepository(db_session)
    verified = _paper_attached(db_session, seeded_topic, "sm.1", "Verified", [])
    unverified = _paper_attached(db_session, seeded_topic, "sm.2", "Unverified", [])
    syn_repo.upsert_for_paper(verified.id, "m", "f", "l", 0.9)
    syn_repo.upsert_for_paper(unverified.id, "m", "f", "l", 0.9)
    pt_repo.set_verified(verified.id, seeded_topic.id, True)

    rows = list_synthesis_matrix_papers(db_session, seeded_topic.id)

    assert [r.arxiv_id for r in rows] == ["sm.1"]
    assert rows[0].title == "Verified"


def test_list_review_picker_papers_tags_default_signals(
    db_session: Session, seeded_topic: Topic
) -> None:
    a = _paper_attached(db_session, seeded_topic, "r.1", "A", [])
    b = _paper_attached(db_session, seeded_topic, "r.2", "B", [])
    c = _paper_attached(db_session, seeded_topic, "r.3", "C", [])

    picks = list_review_picker_papers(
        db_session,
        seeded_topic.id,
        verified_theme_paper_ids={a.id, b.id},
        lm_approved_paper_ids={b.id},
    )

    by_id = {p.id: p for p in picks}
    assert by_id[a.id].is_in_verified_theme and not by_id[a.id].is_lm_approved
    assert by_id[b.id].is_in_verified_theme and by_id[b.id].is_lm_approved
    assert not by_id[c.id].is_in_verified_theme
    assert not by_id[c.id].is_lm_approved
