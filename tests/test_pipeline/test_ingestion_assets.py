from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, date, datetime
from unittest.mock import MagicMock

import pytest
from dagster import build_asset_context
from sqlalchemy.orm import Session

from academicflow.models import ArxivPaper
from academicflow.pipeline.assets import ingestion as ing
from academicflow.pipeline.config import PipelineConfig
from academicflow.storage.enums import PipelineSource, PipelineStatus
from academicflow.storage.models import PipelineRun, Topic
from academicflow.storage.repositories import (
    PaperRepository,
    PaperTopicRepository,
)


def _fake_db(db_session: Session) -> MagicMock:
    db = MagicMock()

    @contextmanager
    def _fake_session():
        yield db_session

    db.session.side_effect = _fake_session
    return db


def _arxiv_paper(arxiv_id: str) -> ArxivPaper:
    return ArxivPaper(
        arxiv_id=arxiv_id,
        title=f"Paper {arxiv_id}",
        authors=["A. Researcher"],
        abstract="abstract",
        pdf_url=f"https://arxiv.org/pdf/{arxiv_id}",
        published=datetime(2026, 6, 1, tzinfo=UTC),
    )


def test_fetch_new_papers_upserts_running_row_and_forwards_window(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    topic = Topic(name="Existing", keywords=["k"])
    db_session.add(topic)
    db_session.flush()

    client = MagicMock()
    client.search.return_value = [_arxiv_paper("win.1")]
    monkeypatch.setattr(ing, "ArxivClient", lambda: client)

    cfg = PipelineConfig(
        topic_name="Existing",
        topic_keywords=["k"],
        source=PipelineSource.MANUAL.value,
        start_date="2026-06-07",
        end_date="2026-06-11",
    )
    ctx = build_asset_context()
    out = ing.fetch_new_papers(
        context=ctx, pipeline_config=cfg, db=_fake_db(db_session)
    )

    assert [p.arxiv_id for p in out] == ["win.1"]
    search_kwargs = client.search.call_args.kwargs
    assert search_kwargs["start_date"] == date(2026, 6, 7)
    assert search_kwargs["end_date"] == date(2026, 6, 11)

    run = db_session.query(PipelineRun).filter_by(topic_id=topic.id).one()
    assert run.status == PipelineStatus.RUNNING
    assert run.source == PipelineSource.MANUAL
    assert run.dagster_run_id == ctx.run_id


def test_filter_processed_drops_already_attached(db_session: Session) -> None:
    topic = Topic(name="T", keywords=["k"])
    db_session.add(topic)
    db_session.flush()
    seen = PaperRepository(db_session).save(arxiv_id="seen.1", title="s", authors=[])
    PaperTopicRepository(db_session).attach(seen.id, topic.id)

    cfg = PipelineConfig(topic_name="T", topic_keywords=["k"])
    out = ing.filter_processed(
        context=build_asset_context(),
        pipeline_config=cfg,
        db=_fake_db(db_session),
        fetch_new_papers=[_arxiv_paper("seen.1"), _arxiv_paper("new.1")],
    )

    assert [p.arxiv_id for p in out] == ["new.1"]


def test_ensure_paper_rows_creates_rows_without_downloading(
    db_session: Session,
) -> None:
    out = ing.ensure_paper_rows(
        context=build_asset_context(),
        db=_fake_db(db_session),
        filter_processed=[_arxiv_paper("eft.1"), _arxiv_paper("eft.2")],
    )

    repo = PaperRepository(db_session)
    saved = [repo.get_by_arxiv_id("eft.1"), repo.get_by_arxiv_id("eft.2")]
    assert all(p is not None for p in saved)
    assert out == [p.id for p in saved if p is not None]
    assert all(p.pdf_local_path is None for p in saved if p is not None)


def test_ensure_paper_rows_reuses_existing_rows(db_session: Session) -> None:
    existing = PaperRepository(db_session).save(
        arxiv_id="eft.reuse", title="old title", authors=[]
    )

    out = ing.ensure_paper_rows(
        context=build_asset_context(),
        db=_fake_db(db_session),
        filter_processed=[_arxiv_paper("eft.reuse")],
    )

    assert out == [existing.id]
