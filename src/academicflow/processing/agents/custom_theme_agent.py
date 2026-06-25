from __future__ import annotations

from pydantic import BaseModel

from academicflow.processing.skills.custom_theme_contribution_skill import (
    NOT_ADDRESSED,
    CustomThemeContributionSkill,
    PaperForCustomTheme,
)
from academicflow.storage.exceptions import RowNotFound
from academicflow.storage.repositories import (
    PaperRepository,
    SynthesisRepository,
    ThemeRepository,
    TopicRepository,
)


class CustomThemeAdded(BaseModel):
    topic_id: int
    theme_id: int
    name: str
    description: str
    total_papers: int
    non_stub_contributions: int


class CustomThemeAgent:
    def __init__(
        self,
        skill: CustomThemeContributionSkill,
        topic_repo: TopicRepository,
        theme_repo: ThemeRepository,
        paper_repo: PaperRepository,
        synthesis_repo: SynthesisRepository,
    ) -> None:
        self._skill = skill
        self._topic_repo = topic_repo
        self._theme_repo = theme_repo
        self._paper_repo = paper_repo
        self._syn_repo = synthesis_repo

    def add_theme(
        self,
        topic_id: int,
        name: str,
        description: str,
    ) -> CustomThemeAdded:
        if not name.strip():
            raise ValueError("Custom theme name must not be empty")
        if not description.strip():
            raise ValueError("Custom theme description must not be empty")

        topic = self._topic_repo.get_by_id(topic_id)
        if topic is None:
            raise RowNotFound(f"Topic {topic_id} not found")

        approved_papers = self._paper_repo.get_by_topic_verified(topic_id)
        if not approved_papers:
            raise ValueError(
                f"Topic {topic_id} has no approved papers — approve papers on "
                "the Literature Matrix before adding a custom theme."
            )

        entries = self._syn_repo.get_by_topic(topic_id, only_verified=True)
        entry_by_paper = {e.paper_id: e for e in entries}

        skill_papers = [
            PaperForCustomTheme(
                paper_id=p.id,
                arxiv_id=p.arxiv_id,
                title=p.title,
                methodology=(
                    entry_by_paper[p.id].methodology if p.id in entry_by_paper else None
                ),
                findings=(
                    entry_by_paper[p.id].findings if p.id in entry_by_paper else None
                ),
                limitations=(
                    entry_by_paper[p.id].limitations if p.id in entry_by_paper else None
                ),
            )
            for p in approved_papers
        ]
        valid_paper_ids = {p.paper_id for p in skill_papers}

        theme = self._theme_repo.create(
            topic_id=topic_id, name=name.strip(), description=description.strip()
        )

        result = self._skill.draft(
            topic_name=topic.name,
            theme_name=theme.name,
            theme_description=theme.description or "",
            papers=skill_papers,
        )

        non_stub = 0
        for contrib in result.contributions:
            if contrib.paper_id not in valid_paper_ids:
                continue
            self._theme_repo.upsert_paper_theme(
                paper_id=contrib.paper_id,
                theme_id=theme.id,
                contribution=contrib.contribution,
            )
            if contrib.contribution.strip() != NOT_ADDRESSED:
                non_stub += 1

        return CustomThemeAdded(
            topic_id=topic_id,
            theme_id=theme.id,
            name=theme.name,
            description=theme.description or "",
            total_papers=len(skill_papers),
            non_stub_contributions=non_stub,
        )
