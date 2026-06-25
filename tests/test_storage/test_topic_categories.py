import pytest
from sqlalchemy.orm import Session

from academicflow.ingestion.categories import InvalidCategoryError
from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.repositories import TopicRepository


def test_create_with_categories_persists(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    topic = repo.create("T2S", ["text to sql"], ["cs.AI", "cs.CL", "cs.DB"])
    assert topic.categories == ["cs.AI", "cs.CL", "cs.DB"]


def test_create_without_categories_defaults_to_empty(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    topic = repo.create("Bare", ["k"])
    assert topic.categories == []


def test_create_dedupes_categories(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    topic = repo.create("Dup", ["k"], ["cs.AI", "cs.AI", "cs.CL"])
    assert topic.categories == ["cs.AI", "cs.CL"]


def test_create_rejects_invalid_category(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    with pytest.raises(InvalidCategoryError):
        repo.create("Bad", ["k"], ["not-a-cat"])


def test_set_categories_updates_existing_topic(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    topic = repo.create("Edit", ["k"], ["cs.AI"])
    repo.set_categories(topic.id, ["cs.CL", "cs.DB"])
    refreshed = repo.get_by_id(topic.id)
    assert refreshed is not None
    assert refreshed.categories == ["cs.CL", "cs.DB"]


def test_set_categories_missing_raises(db_session: Session) -> None:
    repo = TopicRepository(db_session)
    with pytest.raises(RowNotFound):
        repo.set_categories(999_999, ["cs.AI"])
