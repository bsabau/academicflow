from __future__ import annotations

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.models import PaperSynthesis, PaperTheme, Theme


class ThemeRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get_by_topic(self, topic_id: int, only_verified: bool = False) -> list[Theme]:
        stmt = select(Theme).where(Theme.topic_id == topic_id).order_by(Theme.id)
        if only_verified:
            stmt = stmt.where(Theme.is_human_verified.is_(True))
        return list(self._session.scalars(stmt))

    def set_human_verified(self, theme_id: int, is_verified: bool = True) -> Theme:
        theme = self._session.get(Theme, theme_id)
        if theme is None:
            raise RowNotFound(f"Theme {theme_id} not found")
        theme.is_human_verified = is_verified
        self._session.flush()
        return theme

    def update_name_and_description(
        self, theme_id: int, *, name: str, description: str | None
    ) -> Theme:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Theme name must be non-empty")
        clean_description = description.strip() if description else None
        if clean_description == "":
            clean_description = None

        theme = self._session.get(Theme, theme_id)
        if theme is None:
            raise RowNotFound(f"Theme {theme_id} not found")
        theme.name = clean_name
        theme.description = clean_description
        self._session.flush()
        return theme

    def create(self, topic_id: int, name: str, description: str | None) -> Theme:
        clean_name = (name or "").strip()
        if not clean_name:
            raise ValueError("Theme name must be non-empty")
        clean_description = description.strip() if description else None
        if clean_description == "":
            clean_description = None
        theme = Theme(topic_id=topic_id, name=clean_name, description=clean_description)
        self._session.add(theme)
        self._session.flush()
        return theme

    def upsert_paper_theme(
        self, paper_id: int, theme_id: int, contribution: str
    ) -> PaperTheme:
        existing = self._session.get(PaperTheme, (paper_id, theme_id))
        if existing is not None:
            existing.contribution = contribution
            self._session.flush()
            return existing
        row = PaperTheme(
            paper_id=paper_id, theme_id=theme_id, contribution=contribution
        )
        self._session.add(row)
        self._session.flush()
        return row

    def get_paper_themes(self, topic_id: int) -> list[PaperTheme]:
        stmt = (
            select(PaperTheme)
            .join(Theme, Theme.id == PaperTheme.theme_id)
            .where(Theme.topic_id == topic_id)
        )
        return list(self._session.scalars(stmt))

    def replace_for_topic(
        self,
        topic_id: int,
        themes: list[tuple[str, str | None, list[tuple[int, str]]]],
    ) -> list[Theme]:
        self._session.execute(delete(Theme).where(Theme.topic_id == topic_id))
        self._session.execute(
            delete(PaperSynthesis).where(PaperSynthesis.topic_id == topic_id)
        )
        self._session.flush()

        created: list[Theme] = []
        for name, description, paper_contribs in themes:
            theme = Theme(topic_id=topic_id, name=name, description=description)
            self._session.add(theme)
            self._session.flush()
            for paper_id, contribution in paper_contribs:
                self._session.add(
                    PaperTheme(
                        paper_id=paper_id,
                        theme_id=theme.id,
                        contribution=contribution,
                    )
                )
            created.append(theme)
        self._session.flush()
        return created
