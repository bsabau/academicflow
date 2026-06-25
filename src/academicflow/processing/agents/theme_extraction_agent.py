from __future__ import annotations

from pydantic import BaseModel

from academicflow.processing.skills.theme_extraction_skill import (
    MIN_THEME_COUNT,
    FindingForTheme,
    ThemeExtractionResult,
    ThemeExtractionSkill,
)
from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.repositories import (
    PaperRepository,
    SynthesisRepository,
    ThemeRepository,
    TopicRepository,
)


class ThemePersisted(BaseModel):
    id: int
    name: str
    description: str | None
    paper_ids: list[int]


class ThemeExtractionAgentResult(BaseModel):
    topic_id: int
    themes: list[ThemePersisted]


class ThemeExtractionAgent:
    def __init__(
        self,
        skill: ThemeExtractionSkill,
        synthesis_repo: SynthesisRepository,
        theme_repo: ThemeRepository,
        topic_repo: TopicRepository,
        paper_repo: PaperRepository,
    ) -> None:
        self._skill = skill
        self._syn_repo = synthesis_repo
        self._theme_repo = theme_repo
        self._topic_repo = topic_repo
        self._paper_repo = paper_repo

    def extract_for_topic(self, topic_id: int) -> ThemeExtractionAgentResult:
        topic = self._topic_repo.get_by_id(topic_id)
        if topic is None:
            raise RowNotFound(f"Topic {topic_id} not found")

        entries = self._syn_repo.get_by_topic(topic_id, only_verified=True)
        if not entries:
            raise ValueError(
                f"Topic {topic_id} has no approved synthesis entries — approve "
                "findings on the Literature Matrix before requesting themes."
            )
        if len(entries) < MIN_THEME_COUNT:
            raise ValueError(
                f"Topic {topic_id} has only {len(entries)} approved synthesis "
                f"entr{'y' if len(entries) == 1 else 'ies'} — theme extraction "
                f"needs at least {MIN_THEME_COUNT}. Approve more findings on "
                "the Literature Matrix before requesting themes."
            )

        paper_titles = {
            p.id: p.title for p in self._paper_repo.get_by_topic_verified(topic_id)
        }
        findings = [
            FindingForTheme(
                paper_id=e.paper_id,
                title=paper_titles.get(e.paper_id, f"paper {e.paper_id}"),
                methodology=e.methodology,
                findings=e.findings,
                limitations=e.limitations,
            )
            for e in entries
        ]
        valid_paper_ids = set(paper_titles.keys())

        result: ThemeExtractionResult = self._skill.extract(
            topic_name=topic.name,
            topic_keywords=list(topic.keywords),
            findings=findings,
        )

        themes_input: list[tuple[str, str | None, list[tuple[int, str]]]] = []
        for theme in result.themes:
            paper_contribs = [
                (pc.paper_id, pc.contribution)
                for pc in theme.papers
                if pc.paper_id in valid_paper_ids
            ]
            themes_input.append((theme.name, theme.description, paper_contribs))

        created = self._theme_repo.replace_for_topic(topic_id, themes_input)

        return ThemeExtractionAgentResult(
            topic_id=topic_id,
            themes=[
                ThemePersisted(
                    id=t.id,
                    name=t.name,
                    description=t.description,
                    paper_ids=[pt.paper_id for pt in t.paper_themes],
                )
                for t in created
            ],
        )
