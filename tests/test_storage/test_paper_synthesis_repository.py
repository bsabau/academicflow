from __future__ import annotations

from sqlalchemy.orm import Session

from academicflow.storage.models import Paper, Topic
from academicflow.storage.repositories import (
    PaperSynthesisInput,
    PaperSynthesisRepository,
)


def _topic_with_papers(
    session: Session, n: int = 2, name: str = "T"
) -> tuple[Topic, list[Paper]]:
    from academicflow.storage.repositories import PaperTopicRepository

    topic = Topic(name=name, keywords=[])
    session.add(topic)
    session.flush()
    pt_repo = PaperTopicRepository(session)
    papers: list[Paper] = []
    for i in range(n):
        p = Paper(
            arxiv_id=f"2305.{name[0]}{i:04d}",
            title=f"{name}-paper-{i}",
            authors=[],
        )
        session.add(p)
        session.flush()
        pt_repo.attach(p.id, topic.id)
        papers.append(p)
    return topic, papers


def test_upsert_and_get_by_topic(db_session: Session) -> None:
    topic, papers = _topic_with_papers(db_session)
    repo = PaperSynthesisRepository(db_session)

    repo.upsert_many(
        [
            PaperSynthesisInput(
                paper_id=papers[0].id, topic_id=topic.id, content="a", model_used="m1"
            ),
            PaperSynthesisInput(
                paper_id=papers[1].id, topic_id=topic.id, content="b", model_used="m1"
            ),
        ]
    )

    rows = repo.get_by_topic(topic.id)
    assert {(r.paper_id, r.content) for r in rows} == {
        (papers[0].id, "a"),
        (papers[1].id, "b"),
    }


def test_upsert_replaces_existing_row(db_session: Session) -> None:
    topic, papers = _topic_with_papers(db_session, n=1)
    repo = PaperSynthesisRepository(db_session)

    repo.upsert_many(
        [PaperSynthesisInput(paper_id=papers[0].id, topic_id=topic.id, content="v1")]
    )
    repo.upsert_many(
        [PaperSynthesisInput(paper_id=papers[0].id, topic_id=topic.id, content="v2")]
    )

    rows = repo.get_by_topic(topic.id)
    assert len(rows) == 1
    assert rows[0].content == "v2"


def test_same_paper_under_two_topics_keeps_two_rows(db_session: Session) -> None:
    topic_a, papers_a = _topic_with_papers(db_session, n=1, name="A")
    topic_b = Topic(name="B", keywords=[])
    db_session.add(topic_b)
    db_session.flush()
    from academicflow.storage.repositories import PaperTopicRepository

    paper_b = Paper(arxiv_id="2306.99999", title="B-paper", authors=[])
    db_session.add(paper_b)
    db_session.flush()
    PaperTopicRepository(db_session).attach(paper_b.id, topic_b.id)

    repo = PaperSynthesisRepository(db_session)
    repo.upsert_many(
        [
            PaperSynthesisInput(
                paper_id=papers_a[0].id, topic_id=topic_a.id, content="from-a"
            ),
            PaperSynthesisInput(
                paper_id=paper_b.id, topic_id=topic_b.id, content="from-b"
            ),
        ]
    )

    rows_a = repo.get_by_topic(topic_a.id)
    rows_b = repo.get_by_topic(topic_b.id)
    assert {r.content for r in rows_a} == {"from-a"}
    assert {r.content for r in rows_b} == {"from-b"}


def test_empty_upsert_is_noop(db_session: Session) -> None:
    topic, _ = _topic_with_papers(db_session)
    repo = PaperSynthesisRepository(db_session)
    repo.upsert_many([])
    assert repo.get_by_topic(topic.id) == []
