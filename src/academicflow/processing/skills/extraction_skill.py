from __future__ import annotations

from typing import cast

from pydantic import BaseModel, Field

from academicflow.processing.skills.gemini import GeminiPDFSkill
from academicflow.processing.skills.gemini_files import GeminiFileRef


class ExtractionResult(BaseModel):
    methodology: str = Field(..., max_length=2000)
    findings: str = Field(..., max_length=2000)
    limitations: str = Field(..., max_length=2000)
    confidence: float = Field(..., ge=0.0, le=1.0)


class ExtractionSkill(GeminiPDFSkill):
    prompt_file = "extraction_skill.md"
    response_model = ExtractionResult

    def extract(
        self,
        topic_name: str,
        topic_keywords: list[str],
        pdf: bytes | GeminiFileRef,
    ) -> ExtractionResult:
        return cast(
            "ExtractionResult",
            self.run(
                pdf,
                topic_name=topic_name,
                topic_keywords=", ".join(topic_keywords),
            ),
        )
