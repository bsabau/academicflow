from __future__ import annotations

from typing import cast

from pydantic import BaseModel, Field

from academicflow.processing.skills.contributions import (
    FindingSlice,
    PaperContribution,
    format_finding_blocks,
)
from academicflow.processing.skills.gemini import GeminiTextSkill

NOT_ADDRESSED = "Not addressed in this paper."


class PaperForCustomTheme(FindingSlice):
    arxiv_id: str


class CustomThemeContributions(BaseModel):
    contributions: list[PaperContribution]
    confidence_score: float = Field(..., ge=0.0, le=1.0)


class CustomThemeContributionSkill(GeminiTextSkill):
    prompt_file = "custom_theme_contribution_skill.md"
    response_model = CustomThemeContributions

    def draft(
        self,
        topic_name: str,
        theme_name: str,
        theme_description: str,
        papers: list[PaperForCustomTheme],
    ) -> CustomThemeContributions:
        if not papers:
            raise ValueError("CustomThemeContributionSkill needs at least one paper")
        if not theme_name.strip():
            raise ValueError("theme_name must not be empty")
        if not theme_description.strip():
            raise ValueError("theme_description must not be empty")

        user_content = format_finding_blocks(papers)
        result = cast(
            "CustomThemeContributions",
            self.run(
                user_content,
                topic_name=topic_name,
                theme_name=theme_name,
                theme_description=theme_description,
            ),
        )

        valid_ids = {p.paper_id for p in papers}
        result.contributions = [
            c for c in result.contributions if c.paper_id in valid_ids
        ]
        return result
