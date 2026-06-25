from __future__ import annotations

from typing import cast

from pydantic import BaseModel, Field

from academicflow.processing.skills.gemini import GeminiTextSkill


class ContradictionResult(BaseModel):
    is_contradiction: bool
    description: str = Field(..., max_length=600)
    confidence: float = Field(..., ge=0.0, le=1.0)


class ContradictionSkill(GeminiTextSkill):
    prompt_file = "contradiction_skill.md"
    response_model = ContradictionResult
    thinking_level = "medium"

    def arbitrate(
        self,
        finding_a: str,
        finding_b: str,
        paper_a_title: str = "",
        paper_b_title: str = "",
    ) -> ContradictionResult:
        user_content = (
            f"Paper A ({paper_a_title or 'untitled'}):\n{finding_a}\n\n"
            f"Paper B ({paper_b_title or 'untitled'}):\n{finding_b}"
        )
        return cast("ContradictionResult", self.run(user_content))
