from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import Paper, PaperTopic


class PaperRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def save(
        self,
        arxiv_id: str,
        title: str,
        authors: list[str],
        abstract: str | None = None,
        pdf_url: str | None = None,
        pdf_local_path: str | None = None,
        published_at: datetime | None = None,
    ) -> Paper:
        paper = Paper(
            arxiv_id=arxiv_id,
            title=title,
            authors=authors,
            abstract=abstract,
            pdf_url=pdf_url,
            pdf_local_path=pdf_local_path,
            published_at=published_at,
        )
        self._session.add(paper)
        self._session.flush()
        return paper

    def get_or_create_by_arxiv_id(
        self,
        arxiv_id: str,
        *,
        title: str,
        authors: list[str],
        abstract: str | None = None,
        pdf_url: str | None = None,
        pdf_local_path: str | None = None,
        published_at: datetime | None = None,
    ) -> tuple[Paper, bool]:
        stmt = (
            pg_insert(Paper)
            .values(
                arxiv_id=arxiv_id,
                title=title,
                authors=authors,
                abstract=abstract,
                pdf_url=pdf_url,
                pdf_local_path=pdf_local_path,
                published_at=published_at,
            )
            .on_conflict_do_nothing(index_elements=["arxiv_id"])
            .returning(Paper.id)
        )
        inserted_id = self._session.scalar(stmt)
        if inserted_id is not None:
            self._session.flush()
            created = self._session.get(Paper, inserted_id)
            if created is None:
                raise RuntimeError(
                    f"Paper {inserted_id} vanished after INSERT RETURNING"
                )
            return created, True

        existing = self.get_by_arxiv_id(arxiv_id)
        if existing is None:
            raise RuntimeError(
                f"Paper {arxiv_id!r} neither inserted nor found — "
                "concurrent delete during get_or_create?"
            )
        if pdf_local_path and not existing.pdf_local_path:
            existing.pdf_local_path = pdf_local_path
            self._session.flush()
        return existing, False

    def set_processed(
        self, paper_id: int, processed_at: datetime | None = None
    ) -> None:
        paper = self._session.get(Paper, paper_id)
        if paper is None:
            raise RowNotFound(f"Paper {paper_id} not found")
        paper.processed_at = processed_at or datetime.now(UTC)
        self._session.flush()

    def set_gemini_file(self, paper_id: int, uri: str, uploaded_at: datetime) -> None:
        paper = self._session.get(Paper, paper_id)
        if paper is None:
            raise RowNotFound(f"Paper {paper_id} not found")
        paper.gemini_file_uri = uri
        paper.gemini_file_uploaded_at = uploaded_at
        self._session.flush()

    def set_pdf_local_path(self, paper_id: int, pdf_local_path: str) -> None:
        paper = self._session.get(Paper, paper_id)
        if paper is None:
            raise RowNotFound(f"Paper {paper_id} not found")
        paper.pdf_local_path = pdf_local_path
        self._session.flush()

    def get_by_id(self, paper_id: int) -> Paper | None:
        return self._session.get(Paper, paper_id)

    def get_by_ids(self, paper_ids: list[int]) -> list[Paper]:
        if not paper_ids:
            return []
        stmt = select(Paper).where(Paper.id.in_(paper_ids)).order_by(Paper.id)
        return list(self._session.scalars(stmt))

    def get_by_arxiv_id(self, arxiv_id: str) -> Paper | None:
        return self._session.scalar(select(Paper).where(Paper.arxiv_id == arxiv_id))

    def get_unprocessed(self) -> list[Paper]:
        stmt = select(Paper).where(Paper.processed_at.is_(None)).order_by(Paper.id)
        return list(self._session.scalars(stmt))

    def get_by_topic(self, topic_id: int) -> list[Paper]:
        stmt = (
            select(Paper)
            .join(PaperTopic, PaperTopic.paper_id == Paper.id)
            .where(PaperTopic.topic_id == topic_id)
            .order_by(Paper.id)
        )
        return list(self._session.scalars(stmt))

    def get_by_topic_verified(self, topic_id: int) -> list[Paper]:
        stmt = (
            select(Paper)
            .join(PaperTopic, PaperTopic.paper_id == Paper.id)
            .where(PaperTopic.topic_id == topic_id)
            .where(PaperTopic.is_human_verified.is_(True))
            .order_by(Paper.id)
        )
        return list(self._session.scalars(stmt))

    def filter_unattached_arxiv_ids(
        self, topic_id: int, arxiv_ids: list[str]
    ) -> list[str]:
        if not arxiv_ids:
            return []
        stmt = (
            select(Paper.arxiv_id)
            .join(PaperTopic, PaperTopic.paper_id == Paper.id)
            .where(PaperTopic.topic_id == topic_id)
            .where(Paper.arxiv_id.in_(arxiv_ids))
        )
        already_attached = set(self._session.scalars(stmt))
        return [a for a in arxiv_ids if a not in already_attached]
