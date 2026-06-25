from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from academicflow.storage.enums import PipelineSource, PipelineStatus
from academicflow.storage.models import PipelineRun


class PipelineRunRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(
        self,
        topic_id: int,
        status: PipelineStatus,
        papers_scanned: int = 0,
        papers_added: int = 0,
        finished_at: datetime | None = None,
        source: PipelineSource = PipelineSource.SCHEDULED,
        papers_failed: int = 0,
        papers_reused: int = 0,
    ) -> PipelineRun:
        run = PipelineRun(
            topic_id=topic_id,
            status=status,
            source=source,
            papers_scanned=papers_scanned,
            papers_added=papers_added,
            papers_failed=papers_failed,
            papers_reused=papers_reused,
            finished_at=finished_at,
        )
        self._session.add(run)
        self._session.flush()
        return run

    def upsert_by_dagster_run_id(
        self,
        *,
        dagster_run_id: str,
        topic_id: int,
        status: PipelineStatus,
        source: PipelineSource = PipelineSource.SCHEDULED,
        papers_scanned: int = 0,
        papers_added: int = 0,
        papers_failed: int = 0,
        papers_reused: int = 0,
        finished_at: datetime | None = None,
    ) -> PipelineRun:
        existing = self._session.scalar(
            select(PipelineRun).where(PipelineRun.dagster_run_id == dagster_run_id)
        )
        if existing is None:
            existing = PipelineRun(
                topic_id=topic_id,
                status=status,
                source=source,
                dagster_run_id=dagster_run_id,
                papers_scanned=papers_scanned,
                papers_added=papers_added,
                papers_failed=papers_failed,
                papers_reused=papers_reused,
                finished_at=finished_at,
            )
            self._session.add(existing)
        else:
            existing.status = status
            existing.source = source
            existing.papers_scanned = papers_scanned
            existing.papers_added = papers_added
            existing.papers_failed = papers_failed
            existing.papers_reused = papers_reused
            existing.finished_at = finished_at
        self._session.flush()
        return existing

    def get_last_n(self, topic_id: int, n: int) -> list[PipelineRun]:
        stmt = (
            select(PipelineRun)
            .where(PipelineRun.topic_id == topic_id)
            .order_by(PipelineRun.started_at.desc(), PipelineRun.id.desc())
            .limit(n)
        )
        return list(self._session.scalars(stmt))

    def get_last_successful_for_topic(self, topic_id: int) -> PipelineRun | None:
        stmt = (
            select(PipelineRun)
            .where(
                PipelineRun.topic_id == topic_id,
                PipelineRun.status == PipelineStatus.SUCCESS,
                PipelineRun.finished_at.is_not(None),
            )
            .order_by(PipelineRun.finished_at.desc(), PipelineRun.id.desc())
            .limit(1)
        )
        return self._session.scalar(stmt)
