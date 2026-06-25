from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from academicflow.storage.models import (
    LiteratureReview,
    LiteratureReviewPaper,
    LiteratureReviewTheme,
)


class LiteratureReviewRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(
        self,
        topic_id: int,
        title: str,
        content_md: str,
        paper_count: int,
        theme_count: int,
        model_used: str,
        paper_ids: list[int] | None = None,
        theme_ids: list[int] | None = None,
    ) -> LiteratureReview:
        row = LiteratureReview(
            topic_id=topic_id,
            title=title,
            content_md=content_md,
            paper_count=paper_count,
            theme_count=theme_count,
            model_used=model_used,
        )
        self._session.add(row)
        self._session.flush()
        if paper_ids:
            self._session.add_all(
                LiteratureReviewPaper(review_id=row.id, paper_id=pid)
                for pid in dict.fromkeys(paper_ids)
            )
        if theme_ids:
            self._session.add_all(
                LiteratureReviewTheme(review_id=row.id, theme_id=tid)
                for tid in dict.fromkeys(theme_ids)
            )
        if paper_ids or theme_ids:
            self._session.flush()
        return row

    def get_paper_ids(self, review_id: int) -> list[int]:
        rows = self._session.scalars(
            select(LiteratureReviewPaper.paper_id)
            .where(LiteratureReviewPaper.review_id == review_id)
            .order_by(LiteratureReviewPaper.paper_id)
        )
        return list(rows)

    def get_theme_ids(self, review_id: int) -> list[int]:
        rows = self._session.scalars(
            select(LiteratureReviewTheme.theme_id)
            .where(LiteratureReviewTheme.review_id == review_id)
            .order_by(LiteratureReviewTheme.theme_id)
        )
        return list(rows)

    def get_latest_for_topic(self, topic_id: int) -> LiteratureReview | None:
        stmt = (
            select(LiteratureReview)
            .where(LiteratureReview.topic_id == topic_id)
            .order_by(
                LiteratureReview.generated_at.desc(),
                LiteratureReview.id.desc(),
            )
            .limit(1)
        )
        return self._session.scalar(stmt)

    def list_for_topic(self, topic_id: int, limit: int = 10) -> list[LiteratureReview]:
        stmt = (
            select(LiteratureReview)
            .where(LiteratureReview.topic_id == topic_id)
            .order_by(
                LiteratureReview.generated_at.desc(),
                LiteratureReview.id.desc(),
            )
            .limit(limit)
        )
        return list(self._session.scalars(stmt))

    def get_by_id(self, review_id: int) -> LiteratureReview | None:
        return self._session.get(LiteratureReview, review_id)
