from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest
from dagster import build_asset_context
from sqlalchemy.orm import Session

from academicflow.pipeline.assets import ingestion as ing
from academicflow.pipeline.config import PipelineConfig
from academicflow.storage.enums import PipelineSource
from academicflow.storage.repositories import TopicRepository


def test_fetch_new_papers_persists_topic_operator(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    db = MagicMock()

    @contextmanager
    def _fake_session():
        yield db_session

    db.session.side_effect = _fake_session

    client = MagicMock()
    client.search.return_value = []
    monkeypatch.setattr(ing, "ArxivClient", lambda: client)

    cfg = PipelineConfig(
        topic_name="AndTopic",
        topic_keywords=["k1", "k2"],
        topic_operator="and",
        topic_search_field="title",
        source=PipelineSource.TOPIC_CREATED.value,
    )
    out = ing.fetch_new_papers(
        context=build_asset_context(), pipeline_config=cfg, db=db
    )

    assert out == []
    topic = TopicRepository(db_session).get_by_name("AndTopic")
    assert topic is not None
    assert topic.operator == "and"
    assert topic.search_field == "title"
    assert client.search.call_args.kwargs["operator"] == "and"
    assert client.search.call_args.kwargs["field"] == "title"
