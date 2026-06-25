from __future__ import annotations

from typing import cast

from pydantic import BaseModel, Field

from academicflow.processing.skills.contributions import (
    FindingSlice,
    PaperContribution,
    format_finding_blocks,
)
from academicflow.processing.skills.gemini import GeminiTextSkill


class ThemeOut(BaseModel):
    name: str = Field(..., max_length=60)
    description: str = Field(..., max_length=600)
    papers: list[PaperContribution]


MIN_THEME_COUNT = 3


class ThemeExtractionResult(BaseModel):
    themes: list[ThemeOut] = Field(..., min_length=MIN_THEME_COUNT, max_length=5)


class FindingForTheme(FindingSlice):
    pass


class ThemeExtractionSkill(GeminiTextSkill):
    prompt_file = "theme_extraction_skill.md"
    response_model = ThemeExtractionResult

    def extract(
        self,
        topic_name: str,
        topic_keywords: list[str],
        findings: list[FindingForTheme],
    ) -> ThemeExtractionResult:
        if not findings:
            raise ValueError("ThemeExtractionSkill needs at least one finding")
        user_content = format_finding_blocks(findings)
        return cast(
            "ThemeExtractionResult",
            self.run(
                user_content,
                topic_name=topic_name,
                topic_keywords=", ".join(topic_keywords),
            ),
        )
