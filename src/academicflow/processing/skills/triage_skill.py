from __future__ import annotations

from typing import cast

from pydantic import BaseModel, Field

from academicflow.processing.skills.gemini import GeminiPDFSkill
from academicflow.processing.skills.gemini_files import GeminiFileRef


class TriageResult(BaseModel):
    is_relevant: bool
    reason: str = Field(..., max_length=400)
    confidence: float = Field(..., ge=0.0, le=1.0)


class TriageSkill(GeminiPDFSkill):
    prompt_file = "triage_skill.md"
    response_model = TriageResult

    def triage(
        self,
        topic_name: str,
        topic_keywords: list[str],
        pdf: bytes | GeminiFileRef,
    ) -> TriageResult:
        return cast(
            "TriageResult",
            self.run(
                pdf,
                topic_name=topic_name,
                topic_keywords=", ".join(topic_keywords),
            ),
        )
