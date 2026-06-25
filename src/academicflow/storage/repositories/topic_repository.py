from __future__ import annotations

from datetime import date

from sqlalchemy import delete, exists, select
from sqlalchemy.orm import Session

from academicflow.ingestion.categories import normalize_categories
from academicflow.ingestion.keywords import normalize_keywords
from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import Paper, PaperTopic, Topic

_VALID_OPERATORS = {"and", "or"}
_VALID_SEARCH_FIELDS = {"title", "abstract", "all"}


def _validate_operator(operator: str) -> str:
    op = operator.lower()
    if op not in _VALID_OPERATORS:
        raise ValueError(
            f"operator must be one of {sorted(_VALID_OPERATORS)}, got {operator!r}"
        )
    return op


def _validate_search_field(search_field: str) -> str:
    field = search_field.lower()
    if field not in _VALID_SEARCH_FIELDS:
        raise ValueError(
            f"search_field must be one of {sorted(_VALID_SEARCH_FIELDS)}, "
            f"got {search_field!r}"
        )
    return field


class TopicRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def _get_or_raise(self, topic_id: int) -> Topic:
        topic = self._session.get(Topic, topic_id)
        if topic is None:
            raise RowNotFound(f"Topic {topic_id} not found")
        return topic

    def create(
        self,
        name: str,
        keywords: list[str],
        categories: list[str] | None = None,
        operator: str = "or",
        search_field: str = "all",
    ) -> Topic:
        topic = Topic(
            name=name,
            keywords=normalize_keywords(keywords),
            categories=normalize_categories(categories),
            operator=_validate_operator(operator),
            search_field=_validate_search_field(search_field),
        )
        self._session.add(topic)
        self._session.flush()
        return topic

    def set_categories(self, topic_id: int, categories: list[str]) -> Topic:
        topic = self._get_or_raise(topic_id)
        topic.categories = normalize_categories(categories)
        self._session.flush()
        return topic

    def set_keywords(self, topic_id: int, keywords: list[str]) -> Topic:
        topic = self._get_or_raise(topic_id)
        topic.keywords = normalize_keywords(keywords)
        self._session.flush()
        return topic

    def set_last_backfill(
        self,
        topic_id: int,
        *,
        start: date,
        end: date | None,
        cap: int,
    ) -> Topic:
        topic = self._get_or_raise(topic_id)
        topic.last_backfill_start = start
        topic.last_backfill_end = end
        topic.last_backfill_cap = cap
        self._session.flush()
        return topic

    def set_last_backfill_cap(self, topic_id: int, cap: int) -> Topic:
        topic = self._get_or_raise(topic_id)
        topic.last_backfill_cap = cap
        self._session.flush()
        return topic

    def set_operator(self, topic_id: int, operator: str) -> Topic:
        topic = self._get_or_raise(topic_id)
        topic.operator = _validate_operator(operator)
        self._session.flush()
        return topic

    def set_search_field(self, topic_id: int, search_field: str) -> Topic:
        topic = self._get_or_raise(topic_id)
        topic.search_field = _validate_search_field(search_field)
        self._session.flush()
        return topic

    def set_paused(self, topic_id: int, paused: bool) -> Topic:
        topic = self._get_or_raise(topic_id)
        topic.is_paused = paused
        self._session.flush()
        return topic

    def delete(self, topic_id: int) -> None:
        topic = self._get_or_raise(topic_id)
        self._session.delete(topic)
        self._session.flush()

        self._session.execute(
            delete(Paper).where(~exists().where(PaperTopic.paper_id == Paper.id))
        )
        self._session.flush()

    def get_by_id(self, topic_id: int) -> Topic | None:
        return self._session.get(Topic, topic_id)

    def get_by_name(self, name: str) -> Topic | None:
        return self._session.scalar(select(Topic).where(Topic.name == name))

    def get_all(self) -> list[Topic]:
        return list(self._session.scalars(select(Topic).order_by(Topic.id)))
