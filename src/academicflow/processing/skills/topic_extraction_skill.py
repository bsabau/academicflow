from __future__ import annotations

from typing import cast

from pydantic import BaseModel, Field

from academicflow.ingestion.categories import ALL_CATEGORIES, CATEGORY_LABELS
from academicflow.ingestion.keywords import normalize_keywords
from academicflow.processing.skills.gemini import GeminiTextSkill


class TopicSuggestion(BaseModel):
    name: str = Field(..., max_length=60)
    keywords: list[str] = Field(..., min_length=3, max_length=8)
    categories: list[str] = Field(..., min_length=0, max_length=10)
    confidence_score: float = Field(..., ge=0.0, le=1.0)


class TopicExtractionSkill(GeminiTextSkill):
    prompt_file = "topic_extraction_skill.md"
    response_model = TopicSuggestion

    def extract(self, description: str) -> TopicSuggestion:
        text = description.strip()
        if not text:
            raise ValueError("TopicExtractionSkill needs a non-empty description")
        result = cast(
            "TopicSuggestion", self.run(text, category_list=_format_category_list())
        )
        updates: dict[str, object] = {}
        valid = [c for c in result.categories if c in ALL_CATEGORIES]
        if valid != result.categories:
            updates["categories"] = valid
        normalized = normalize_keywords(result.keywords)
        if normalized != result.keywords:
            updates["keywords"] = normalized
        if updates:
            result = result.model_copy(update=updates)
        return result


def _format_category_list() -> str:
    return "\n".join(f"- {CATEGORY_LABELS[code]}" for code in ALL_CATEGORIES)
