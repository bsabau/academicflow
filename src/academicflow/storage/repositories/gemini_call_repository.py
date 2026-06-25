from __future__ import annotations

from datetime import UTC, datetime, timedelta

from pydantic import BaseModel
from sqlalchemy import case, desc, func, select
from sqlalchemy.orm import Session

from academicflow.storage.models import GeminiCall


class GeminiWindowSummary(BaseModel):
    calls: int
    total_tokens: int
    failures: int


class GeminiCallRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record(
        self,
        *,
        skill_class: str,
        model: str,
        topic_id: int | None,
        paper_id: int | None,
        latency_ms: int,
        prompt_tokens: int | None,
        output_tokens: int | None,
        total_tokens: int | None,
        success: bool,
        error_message: str | None,
        prompt_text: str | None = None,
        response_text: str | None = None,
    ) -> GeminiCall:
        row = GeminiCall(
            skill_class=skill_class,
            model=model,
            topic_id=topic_id,
            paper_id=paper_id,
            latency_ms=latency_ms,
            prompt_tokens=prompt_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            success=success,
            error_message=error_message,
            prompt_text=prompt_text,
            response_text=response_text,
        )
        self._session.add(row)
        self._session.flush()
        return row

    def list_recent(self, limit: int = 100) -> list[GeminiCall]:
        stmt = (
            select(GeminiCall)
            .order_by(desc(GeminiCall.created_at), desc(GeminiCall.id))
            .limit(limit)
        )
        return list(self._session.scalars(stmt))

    def count_since(self, since: datetime) -> int:
        return int(
            self._session.scalar(
                select(func.count(GeminiCall.id)).where(GeminiCall.created_at >= since)
            )
            or 0
        )

    def window_summary(self, hours: int) -> GeminiWindowSummary:
        horizon = datetime.now(UTC) - timedelta(hours=hours)
        stmt = select(
            func.count(GeminiCall.id).label("calls"),
            func.coalesce(func.sum(GeminiCall.total_tokens), 0).label("total_tokens"),
            func.coalesce(
                func.sum(case((GeminiCall.success.is_(False), 1), else_=0)), 0
            ).label("failures"),
        ).where(GeminiCall.created_at >= horizon)
        row = self._session.execute(stmt).one()
        return GeminiWindowSummary(
            calls=int(row.calls or 0),
            total_tokens=int(row.total_tokens or 0),
            failures=int(row.failures or 0),
        )
