from datetime import UTC, datetime

import pytest
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import Paper, Topic
from academicflow.storage.repositories import (
    PaperRepository,
    PaperTopicRepository,
)


def _topic(session: Session, name: str = "T") -> Topic:
    t = Topic(name=name, keywords=[])
    session.add(t)
    session.flush()
    return t


def test_save_persists_paper(db_session: Session) -> None:
    repo = PaperRepository(db_session)

    paper = repo.save(
        arxiv_id="2401.00001",
        title="On Test Papers",
        authors=["Alice", "Bob"],
        abstract="abstract",
        pdf_url="https://arxiv.org/pdf/2401.00001.pdf",
    )

    assert paper.id is not None
    assert paper.arxiv_id == "2401.00001"
    assert paper.authors == ["Alice", "Bob"]
    assert paper.processed_at is None


def test_get_by_id_returns_row(db_session: Session) -> None:
    repo = PaperRepository(db_session)
    paper = repo.save(arxiv_id="2401.0g.1", title="g", authors=[])

    found = repo.get_by_id(paper.id)

    assert found is not None
    assert found.id == paper.id
    assert found.arxiv_id == "2401.0g.1"


def test_get_by_id_missing_returns_none(db_session: Session) -> None:
    repo = PaperRepository(db_session)
    assert repo.get_by_id(99999) is None


def test_get_by_arxiv_id_returns_paper(db_session: Session) -> None:
    repo = PaperRepository(db_session)
    repo.save(arxiv_id="2401.00002", title="x", authors=[])

    found = repo.get_by_arxiv_id("2401.00002")

    assert found is not None
    assert found.title == "x"


def test_get_by_arxiv_id_missing_returns_none(db_session: Session) -> None:
    repo = PaperRepository(db_session)
    assert repo.get_by_arxiv_id("does.not.exist") is None


def test_get_unprocessed_only_returns_unprocessed(db_session: Session) -> None:
    repo = PaperRepository(db_session)
    unprocessed = repo.save(arxiv_id="u.1", title="u", authors=[])
    processed = repo.save(arxiv_id="p.1", title="p", authors=[])
    processed.processed_at = datetime.now(UTC)
    db_session.flush()

    result = repo.get_unprocessed()

    assert [p.id for p in result] == [unprocessed.id]


def test_filter_unattached_arxiv_ids_returns_only_unattached(
    db_session: Session,
) -> None:
    topic = _topic(db_session)
    repo = PaperRepository(db_session)
    pt_repo = PaperTopicRepository(db_session)
    p1 = repo.save(arxiv_id="seen.1", title="x", authors=[])
    p2 = repo.save(arxiv_id="seen.2", title="x", authors=[])
    pt_repo.attach(p1.id, topic.id)
    pt_repo.attach(p2.id, topic.id)

    result = repo.filter_unattached_arxiv_ids(
        topic.id, ["seen.1", "new.1", "seen.2", "new.2"]
    )

    assert result == ["new.1", "new.2"]


def test_filter_unattached_arxiv_ids_empty_input(db_session: Session) -> None:
    topic = _topic(db_session)
    repo = PaperRepository(db_session)
    assert repo.filter_unattached_arxiv_ids(topic.id, []) == []


def test_filter_unattached_arxiv_ids_other_topic_does_not_dedup(
    db_session: Session,
) -> None:
    topic_a = _topic(db_session, "A")
    topic_b = _topic(db_session, "B")
    repo = PaperRepository(db_session)
    pt_repo = PaperTopicRepository(db_session)
    paper = repo.save(arxiv_id="shared.1", title="x", authors=[])
    pt_repo.attach(paper.id, topic_b.id)

    assert repo.filter_unattached_arxiv_ids(topic_a.id, ["shared.1"]) == ["shared.1"]


def test_get_by_topic_filters_by_attachment(db_session: Session) -> None:
    topic_a = _topic(db_session, "A")
    topic_b = _topic(db_session, "B")
    repo = PaperRepository(db_session)
    pt_repo = PaperTopicRepository(db_session)
    a1 = repo.save(arxiv_id="a.1", title="a1", authors=[])
    a2 = repo.save(arxiv_id="a.2", title="a2", authors=[])
    b1 = repo.save(arxiv_id="b.1", title="b1", authors=[])
    pt_repo.attach(a1.id, topic_a.id)
    pt_repo.attach(a2.id, topic_a.id)
    pt_repo.attach(b1.id, topic_b.id)

    result = repo.get_by_topic(topic_a.id)

    assert [p.id for p in result] == [a1.id, a2.id]


def test_set_processed_stamps_now(db_session: Session) -> None:
    repo = PaperRepository(db_session)
    paper = repo.save(arxiv_id="proc.1", title="x", authors=[])

    repo.set_processed(paper.id)

    assert paper.processed_at is not None


def test_set_processed_missing_raises(db_session: Session) -> None:
    with pytest.raises(RowNotFound):
        PaperRepository(db_session).set_processed(99999)


def test_set_gemini_file_persists_ref(db_session: Session) -> None:
    repo = PaperRepository(db_session)
    paper = repo.save(arxiv_id="gf.1", title="x", authors=[])
    uploaded = datetime.now(UTC)

    repo.set_gemini_file(paper.id, "files/abc123", uploaded)

    assert paper.gemini_file_uri == "files/abc123"
    assert paper.gemini_file_uploaded_at == uploaded


def test_set_gemini_file_missing_raises(db_session: Session) -> None:
    with pytest.raises(RowNotFound):
        PaperRepository(db_session).set_gemini_file(99999, "files/x", datetime.now(UTC))


def test_get_or_create_by_arxiv_id_creates_when_missing(db_session: Session) -> None:
    repo = PaperRepository(db_session)

    paper, created = repo.get_or_create_by_arxiv_id(
        arxiv_id="goc.1", title="x", authors=[]
    )

    assert created is True
    assert paper.id is not None


def test_get_or_create_by_arxiv_id_returns_existing(db_session: Session) -> None:
    repo = PaperRepository(db_session)
    first = repo.save(arxiv_id="goc.2", title="x", authors=[])

    again, created = repo.get_or_create_by_arxiv_id(
        arxiv_id="goc.2", title="ignored", authors=[]
    )

    assert created is False
    assert again.id == first.id


def test_get_or_create_by_arxiv_id_is_race_safe(engine: Engine) -> None:
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    s1 = SessionLocal()
    s2 = SessionLocal()
    try:
        paper_a, created_a = PaperRepository(s1).get_or_create_by_arxiv_id(
            arxiv_id="race.1", title="A", authors=["a"]
        )
        s1.commit()
        paper_b, created_b = PaperRepository(s2).get_or_create_by_arxiv_id(
            arxiv_id="race.1", title="B", authors=["b"]
        )
        s2.commit()

        assert created_a is True
        assert created_b is False
        assert paper_a.id == paper_b.id
    finally:
        s1.close()
        s2.close()
        cleanup = SessionLocal()
        cleanup.query(Paper).filter(Paper.arxiv_id == "race.1").delete()
        cleanup.commit()
        cleanup.close()
