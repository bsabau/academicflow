from sqlalchemy.orm import Session

from academicflow.storage.models import Paper, Theme, Topic
from academicflow.storage.repositories import LiteratureReviewRepository


def _topic(session: Session, name: str = "T") -> Topic:
    t = Topic(name=name, keywords=[])
    session.add(t)
    session.flush()
    return t


def _save(repo: LiteratureReviewRepository, topic_id: int, content: str):
    return repo.save(
        topic_id=topic_id,
        title=f"Lit Review {content}",
        content_md=f"# {content}",
        paper_count=3,
        theme_count=2,
        model_used="gemini-3.1-flash-lite",
    )


def test_get_latest_for_topic_returns_newest(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = LiteratureReviewRepository(db_session)
    _save(repo, topic.id, "first")
    second = _save(repo, topic.id, "second")

    latest = repo.get_latest_for_topic(topic.id)
    assert latest is not None
    assert latest.id == second.id


def test_list_for_topic_orders_newest_first_and_respects_limit(
    db_session: Session,
) -> None:
    topic = _topic(db_session)
    repo = LiteratureReviewRepository(db_session)
    rows = [_save(repo, topic.id, f"v{i}") for i in range(5)]

    listed = repo.list_for_topic(topic.id, limit=3)
    assert [r.id for r in listed] == [rows[4].id, rows[3].id, rows[2].id]


def test_save_persists_paper_and_theme_contributors(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = LiteratureReviewRepository(db_session)

    p1 = Paper(arxiv_id="2401.0001", title="A", authors=[])
    p2 = Paper(arxiv_id="2401.0002", title="B", authors=[])
    t1 = Theme(topic_id=topic.id, name="Theme A")
    t2 = Theme(topic_id=topic.id, name="Theme B")
    db_session.add_all([p1, p2, t1, t2])
    db_session.flush()

    row = repo.save(
        topic_id=topic.id,
        title="Lit Review",
        content_md="# x",
        paper_count=2,
        theme_count=2,
        model_used="gemini-3.1-flash-lite",
        paper_ids=[p1.id, p2.id, p1.id],
        theme_ids=[t1.id, t2.id],
    )

    assert repo.get_paper_ids(row.id) == sorted([p1.id, p2.id])
    assert repo.get_theme_ids(row.id) == sorted([t1.id, t2.id])


def test_paper_delete_cascades_to_contributor_row(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = LiteratureReviewRepository(db_session)

    p1 = Paper(arxiv_id="2402.0001", title="A", authors=[])
    p2 = Paper(arxiv_id="2402.0002", title="B", authors=[])
    db_session.add_all([p1, p2])
    db_session.flush()
    row = repo.save(
        topic_id=topic.id,
        title="L",
        content_md="x",
        paper_count=2,
        theme_count=0,
        model_used="m",
        paper_ids=[p1.id, p2.id],
    )

    db_session.delete(p1)
    db_session.flush()

    assert repo.get_paper_ids(row.id) == [p2.id]


def test_save_without_contributors_keeps_join_tables_empty(
    db_session: Session,
) -> None:
    topic = _topic(db_session)
    repo = LiteratureReviewRepository(db_session)

    row = _save(repo, topic.id, "legacy")

    assert repo.get_paper_ids(row.id) == []
    assert repo.get_theme_ids(row.id) == []


def test_list_for_topic_scoped_to_topic(db_session: Session) -> None:
    t1 = _topic(db_session, "alpha")
    t2 = _topic(db_session, "beta")
    repo = LiteratureReviewRepository(db_session)
    _save(repo, t1.id, "t1")
    other = _save(repo, t2.id, "t2")

    listed = repo.list_for_topic(t2.id)
    assert [r.id for r in listed] == [other.id]
