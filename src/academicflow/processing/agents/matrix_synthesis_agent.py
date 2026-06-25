from __future__ import annotations

import logging
from collections import defaultdict

from pydantic import BaseModel

from academicflow.processing.skills.matrix_synthesis_skill import (
    MatrixSynthesisInput,
    MatrixSynthesisSkill,
    PaperThemeView,
    PaperView,
    ThemeContributionView,
    ThemeView,
)
from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.repositories import (
    PaperRepository,
    PaperSynthesisInput,
    PaperSynthesisRepository,
    ThemeRepository,
    ThemeSynthesisInput,
    ThemeSynthesisRepository,
    TopicRepository,
)

_log = logging.getLogger(__name__)


class ThemeSynthesisPersisted(BaseModel):
    theme_id: int
    content: str


class PaperSynthesisPersisted(BaseModel):
    paper_id: int
    content: str


class MatrixSynthesisDocument(BaseModel):
    topic_id: int
    model_used: str
    theme_syntheses: list[ThemeSynthesisPersisted]
    paper_syntheses: list[PaperSynthesisPersisted]


class MatrixSynthesisAgent:
    def __init__(
        self,
        skill: MatrixSynthesisSkill,
        topic_repo: TopicRepository,
        theme_repo: ThemeRepository,
        paper_repo: PaperRepository,
        theme_synthesis_repo: ThemeSynthesisRepository,
        paper_synthesis_repo: PaperSynthesisRepository,
        model_name: str,
    ) -> None:
        self._skill = skill
        self._topic_repo = topic_repo
        self._theme_repo = theme_repo
        self._paper_repo = paper_repo
        self._theme_synth_repo = theme_synthesis_repo
        self._paper_synth_repo = paper_synthesis_repo
        self._model_name = model_name

    def generate_for_topic(self, topic_id: int) -> MatrixSynthesisDocument:
        topic = self._topic_repo.get_by_id(topic_id)
        if topic is None:
            raise RowNotFound(f"Topic {topic_id} not found")

        themes = self._theme_repo.get_by_topic(topic_id)
        if not themes:
            raise ValueError(
                f"Topic {topic_id} has no themes yet — run theme extraction "
                "before regenerating the matrix syntheses."
            )

        cells = self._theme_repo.get_paper_themes(topic_id)
        papers = self._paper_repo.get_by_topic(topic_id)
        paper_titles = {p.id: p.title for p in papers}
        theme_names = {t.id: t.name for t in themes}

        cells_by_theme: dict[int, list[tuple[int, str]]] = defaultdict(list)
        cells_by_paper: dict[int, list[tuple[int, str]]] = defaultdict(list)
        for c in cells:
            cells_by_theme[c.theme_id].append((c.paper_id, c.contribution))
            cells_by_paper[c.paper_id].append((c.theme_id, c.contribution))

        theme_views = [
            ThemeView(
                theme_id=t.id,
                name=t.name,
                description=t.description,
                contributions=[
                    ThemeContributionView(
                        paper_id=pid,
                        paper_title=paper_titles.get(pid, f"paper {pid}"),
                        contribution=contribution,
                    )
                    for pid, contribution in cells_by_theme.get(t.id, [])
                ],
            )
            for t in themes
        ]
        paper_views = [
            PaperView(
                paper_id=p.id,
                title=p.title,
                themes_for_this_paper=[
                    PaperThemeView(
                        theme_id=tid,
                        theme_name=theme_names.get(tid, f"theme {tid}"),
                        contribution=contribution,
                    )
                    for tid, contribution in cells_by_paper.get(p.id, [])
                ],
            )
            for p in papers
        ]

        result = self._skill.synthesize(
            MatrixSynthesisInput(
                topic_name=topic.name,
                themes=theme_views,
                papers=paper_views,
            )
        )

        valid_theme_ids = {t.id for t in themes}
        valid_paper_ids = {p.id for p in papers}

        theme_rows = [
            ThemeSynthesisInput(
                theme_id=ts.theme_id,
                content=ts.content,
                model_used=self._model_name,
            )
            for ts in result.theme_syntheses
            if ts.theme_id in valid_theme_ids
        ]
        paper_rows = [
            PaperSynthesisInput(
                paper_id=ps.paper_id,
                topic_id=topic_id,
                content=ps.content,
                model_used=self._model_name,
            )
            for ps in result.paper_syntheses
            if ps.paper_id in valid_paper_ids
        ]

        missing_themes = sorted(valid_theme_ids - {r.theme_id for r in theme_rows})
        missing_papers = sorted(valid_paper_ids - {r.paper_id for r in paper_rows})
        if missing_themes or missing_papers:
            _log.warning(
                "Matrix synthesis for topic %s is incomplete: no synthesis for "
                "theme_ids=%s, paper_ids=%s",
                topic_id,
                missing_themes,
                missing_papers,
            )

        self._theme_synth_repo.upsert_many(theme_rows)
        self._paper_synth_repo.upsert_many(paper_rows)

        return MatrixSynthesisDocument(
            topic_id=topic_id,
            model_used=self._model_name,
            theme_syntheses=[
                ThemeSynthesisPersisted(theme_id=r.theme_id, content=r.content)
                for r in theme_rows
            ],
            paper_syntheses=[
                PaperSynthesisPersisted(paper_id=r.paper_id, content=r.content)
                for r in paper_rows
            ],
        )
