from datetime import date

import pytest
from sqlalchemy.orm import Session

from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.repositories import TopicRepository


def test_create_persists_topic(db_session: Session) -> None:
    repo = TopicRepository(db_session)

    topic = repo.create(name="RLHF", keywords=["rlhf", "alignment"])

    assert topic.id is not None
    assert topic.name == "RLHF"
    assert topic.keywords == ["rlhf", "alignment"]
    assert topic.created_at is not None


def test_get_by_id_returns_topic(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    created = repo.create(name="Diffusion", keywords=["diffusion"])

    fetched = repo.get_by_id(created.id)

    assert fetched is not None
    assert fetched.id == created.id


def test_get_by_id_missing_returns_none(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    assert repo.get_by_id(99999) is None


def test_get_all_returns_all_topics_ordered(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    a = repo.create(name="A", keywords=[])
    b = repo.create(name="B", keywords=[])

    topics = repo.get_all()

    assert [t.id for t in topics] == [a.id, b.id]


def test_get_all_empty(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    assert repo.get_all() == []


def test_create_normalizes_hyphenated_keywords(db_session: Session) -> None:
    repo = TopicRepository(db_session)

    topic = repo.create(
        name="LLM Eval",
        keywords=["Large-Language-Models", "  Evaluation  ", "large language models"],
    )

    assert topic.keywords == ["large language models", "evaluation"]


def test_set_keywords_persists_and_normalizes(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    created = repo.create(name="RAG", keywords=["rag"])

    updated = repo.set_keywords(
        created.id,
        ["Retrieval-Augmented-Generation", "clinical qa", "Clinical QA", "  "],
    )

    assert updated.keywords == ["retrieval augmented generation", "clinical qa"]

    fetched = repo.get_by_id(created.id)
    assert fetched is not None
    assert fetched.keywords == ["retrieval augmented generation", "clinical qa"]


def test_set_keywords_missing_topic_raises(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    with pytest.raises(RowNotFound, match="Topic 99999 not found"):
        repo.set_keywords(99999, ["x"])


def test_set_last_backfill_persists_and_overwrites(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    created = repo.create(name="Backfill Topic", keywords=["bf"])

    assert created.last_backfill_start is None
    assert created.last_backfill_end is None
    assert created.last_backfill_cap is None

    repo.set_last_backfill(
        created.id,
        start=date(2026, 1, 1),
        end=date(2026, 3, 1),
        cap=50,
    )
    fetched = repo.get_by_id(created.id)
    assert fetched is not None
    assert fetched.last_backfill_start == date(2026, 1, 1)
    assert fetched.last_backfill_end == date(2026, 3, 1)
    assert fetched.last_backfill_cap == 50

    repo.set_last_backfill(
        created.id,
        start=date(2025, 12, 1),
        end=None,
        cap=120,
    )
    fetched = repo.get_by_id(created.id)
    assert fetched is not None
    assert fetched.last_backfill_start == date(2025, 12, 1)
    assert fetched.last_backfill_end is None
    assert fetched.last_backfill_cap == 120


def test_set_last_backfill_missing_topic_raises(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    with pytest.raises(RowNotFound, match="Topic 99999 not found"):
        repo.set_last_backfill(99999, start=date.today(), end=None, cap=10)


def test_set_last_backfill_cap_persists_without_touching_dates(
    db_session: Session,
) -> None:
    repo = TopicRepository(db_session)
    created = repo.create(name="Cap Only", keywords=["co"])

    repo.set_last_backfill_cap(created.id, 15)

    fetched = repo.get_by_id(created.id)
    assert fetched is not None
    assert fetched.last_backfill_cap == 15
    assert fetched.last_backfill_start is None
    assert fetched.last_backfill_end is None


def test_set_last_backfill_cap_missing_topic_raises(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    with pytest.raises(RowNotFound, match="Topic 99999 not found"):
        repo.set_last_backfill_cap(99999, 10)


def test_create_defaults_is_paused_false(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    topic = repo.create(name="Paused Default", keywords=["x"])
    assert topic.is_paused is False


def test_set_paused_toggles_persists(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    created = repo.create(name="Toggle", keywords=["t"])

    repo.set_paused(created.id, True)
    fetched = repo.get_by_id(created.id)
    assert fetched is not None and fetched.is_paused is True

    repo.set_paused(created.id, False)
    fetched = repo.get_by_id(created.id)
    assert fetched is not None and fetched.is_paused is False


def test_set_paused_missing_topic_raises(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    with pytest.raises(RowNotFound, match="Topic 99999 not found"):
        repo.set_paused(99999, True)


def test_create_defaults_operator_or(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    topic = repo.create(name="Op Default", keywords=["x"])
    assert topic.operator == "or"


def test_create_accepts_explicit_operator(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    topic = repo.create(name="Strict", keywords=["x"], operator="and")
    assert topic.operator == "and"


def test_set_operator_toggles_and_persists(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    created = repo.create(name="OpToggle", keywords=["t"])

    repo.set_operator(created.id, "and")
    fetched = repo.get_by_id(created.id)
    assert fetched is not None and fetched.operator == "and"

    repo.set_operator(created.id, "or")
    fetched = repo.get_by_id(created.id)
    assert fetched is not None and fetched.operator == "or"


def test_set_operator_rejects_invalid(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    created = repo.create(name="OpBad", keywords=["t"])
    with pytest.raises(ValueError, match="operator must be"):
        repo.set_operator(created.id, "xor")


def test_set_operator_missing_topic_raises(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    with pytest.raises(RowNotFound, match="Topic 99999 not found"):
        repo.set_operator(99999, "and")


def test_create_defaults_search_field_all(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    topic = repo.create(name="Field Default", keywords=["x"])
    assert topic.search_field == "all"


def test_create_accepts_explicit_search_field(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    topic = repo.create(name="TitleOnly", keywords=["x"], search_field="title")
    assert topic.search_field == "title"


def test_set_search_field_persists(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    created = repo.create(name="FieldToggle", keywords=["t"])

    repo.set_search_field(created.id, "abstract")
    fetched = repo.get_by_id(created.id)
    assert fetched is not None and fetched.search_field == "abstract"


def test_set_search_field_rejects_invalid(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    created = repo.create(name="FieldBad", keywords=["t"])
    with pytest.raises(ValueError, match="search_field must be"):
        repo.set_search_field(created.id, "fulltext")


def test_set_search_field_missing_topic_raises(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    with pytest.raises(RowNotFound, match="Topic 99999 not found"):
        repo.set_search_field(99999, "title")


def test_get_by_name_returns_match(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    created = repo.create(name="ByName", keywords=["k"])
    fetched = repo.get_by_name("ByName")
    assert fetched is not None
    assert fetched.id == created.id


def test_get_by_name_none_when_missing(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    assert repo.get_by_name("NoSuchTopic") is None


def test_get_by_name_is_exact_not_prefix(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    repo.create(name="Prefix", keywords=["k"])
    assert repo.get_by_name("Prefix Extra") is None
    assert repo.get_by_name("prefix") is None
