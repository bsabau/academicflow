from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy.orm import Session

from academicflow.dashboard import queries as q
from academicflow.dashboard.queries import (
    daily_landings_by_topic,
    list_topic_summaries,
    pipeline_run_outcomes,
)
from academicflow.storage.enums import PipelineStatus
from academicflow.storage.models import Paper, Theme, Topic
from academicflow.storage.repositories import (
    PaperRepository,
    PaperTopicRepository,
    PipelineRunRepository,
    SynthesisRepository,
)


@pytest.fixture
def frozen_now(monkeypatch: pytest.MonkeyPatch) -> datetime:
    now = datetime(2026, 5, 21, 12, 0, tzinfo=UTC)
    monkeypatch.setattr(q, "_now_utc", lambda: now)
    return now


def _seed_paper_at(
    db_session: Session,
    topic_id: int,
    arxiv_id: str,
    created_at: datetime,
) -> Paper:
    paper = PaperRepository(db_session).save(
        arxiv_id=arxiv_id,
        title=f"paper {arxiv_id}",
        authors=["A. N. Other"],
    )
    PaperTopicRepository(db_session).attach(paper.id, topic_id)
    paper.created_at = created_at
    db_session.flush()
    return paper


def test_list_topic_summaries_per_topic_counts_and_sparkline(
    db_session: Session, seeded_topic: Topic, frozen_now: datetime
) -> None:
    second = Topic(name="Other Topic", keywords=["x"])
    db_session.add(second)
    db_session.flush()

    _seed_paper_at(db_session, seeded_topic.id, "1.1", frozen_now - timedelta(days=2))
    _seed_paper_at(db_session, seeded_topic.id, "1.2", frozen_now - timedelta(days=50))
    _seed_paper_at(db_session, second.id, "2.1", frozen_now - timedelta(days=10))

    syn_repo = SynthesisRepository(db_session)
    p1 = db_session.query(Paper).filter_by(arxiv_id="1.1").one()
    p2 = db_session.query(Paper).filter_by(arxiv_id="2.1").one()
    syn_repo.upsert_for_paper(p1.id, "m", "f", "l", 0.9)
    PaperTopicRepository(db_session).set_verified(p1.id, seeded_topic.id, True)
    syn_repo.upsert_for_paper(p2.id, "m", "f", "l", 0.8)

    t1 = Theme(topic_id=seeded_topic.id, name="theme A", is_human_verified=True)
    t2 = Theme(topic_id=second.id, name="theme B")
    db_session.add_all([t1, t2])
    db_session.flush()

    PipelineRunRepository(db_session).save(
        topic_id=seeded_topic.id, status=PipelineStatus.SUCCESS, papers_added=2
    )
    PipelineRunRepository(db_session).save(
        topic_id=second.id, status=PipelineStatus.FAILED, papers_added=0
    )

    rows = list_topic_summaries(db_session)

    by_name = {r.name: r for r in rows}
    assert set(by_name) == {"LLM Evaluation", "Other Topic"}

    one = by_name["LLM Evaluation"]
    assert one.paper_count == 2
    assert one.papers_last_30d == 1
    assert one.synthesis_total == 1
    assert one.synthesis_approved == 1
    assert one.themes_verified == 1 and one.themes_total == 1
    assert one.last_run_status == PipelineStatus.SUCCESS
    assert len(one.sparkline_28d) == 28
    assert one.sparkline_28d[25] == 1
    assert sum(one.sparkline_28d) == 1

    two = by_name["Other Topic"]
    assert two.last_run_status == PipelineStatus.FAILED
    assert two.synthesis_approved == 0
    assert two.themes_verified == 0 and two.themes_total == 1


def test_list_topic_summaries_empty_database_is_empty_list(
    db_session: Session,
) -> None:
    assert list_topic_summaries(db_session) == []


def test_daily_landings_groups_by_day_and_topic(
    db_session: Session, seeded_topic: Topic, frozen_now: datetime
) -> None:
    other = Topic(name="Other", keywords=["x"])
    db_session.add(other)
    db_session.flush()

    day_a = frozen_now - timedelta(days=5)
    day_b = frozen_now - timedelta(days=10)
    _seed_paper_at(db_session, seeded_topic.id, "a1", day_a)
    _seed_paper_at(db_session, seeded_topic.id, "a2", day_a)
    _seed_paper_at(db_session, seeded_topic.id, "b1", day_b)
    _seed_paper_at(db_session, other.id, "o1", day_a)
    _seed_paper_at(db_session, seeded_topic.id, "old", frozen_now - timedelta(days=40))

    rows = daily_landings_by_topic(db_session, days=30)

    summary = {(r.day.date(), r.topic_name): r.paper_count for r in rows}
    assert summary[(day_a.date(), "LLM Evaluation")] == 2
    assert summary[(day_b.date(), "LLM Evaluation")] == 1
    assert summary[(day_a.date(), "Other")] == 1
    assert all(r.day.date() != (frozen_now - timedelta(days=40)).date() for r in rows)


def test_pipeline_run_outcomes_buckets_unknown_statuses_into_in_flight(
    db_session: Session, seeded_topic: Topic, frozen_now: datetime
) -> None:
    repo = PipelineRunRepository(db_session)
    repo.save(topic_id=seeded_topic.id, status=PipelineStatus.SUCCESS)
    repo.save(topic_id=seeded_topic.id, status=PipelineStatus.SUCCESS)
    repo.save(topic_id=seeded_topic.id, status=PipelineStatus.FAILED)
    repo.save(topic_id=seeded_topic.id, status=PipelineStatus.QUEUED)
    repo.save(topic_id=seeded_topic.id, status=PipelineStatus.RUNNING)
    repo.save(topic_id=seeded_topic.id, status=PipelineStatus.CANCELED)

    stale = repo.save(topic_id=seeded_topic.id, status=PipelineStatus.SUCCESS)
    stale.started_at = frozen_now - timedelta(days=45)
    db_session.flush()

    counts = pipeline_run_outcomes(db_session, days=30)

    assert counts.success == 2
    assert counts.failed == 1
    assert counts.canceled == 1
    assert counts.in_flight == 2
    assert counts.total == 6
