from __future__ import annotations

from typing import cast

from academicflow.processing.skills.gemini import GeminiTextSkill
from academicflow.processing.skills.triage_skill import TriageResult


class TriageTextSkill(GeminiTextSkill):
    prompt_file = "triage_text_skill.md"
    response_model = TriageResult

    def triage(
        self,
        topic_name: str,
        topic_keywords: list[str],
        paper_title: str,
        paper_abstract: str,
    ) -> TriageResult:
        body = f"# Title\n{paper_title.strip()}\n\n# Abstract\n{paper_abstract.strip()}"
        return cast(
            "TriageResult",
            self.run(
                body,
                topic_name=topic_name,
                topic_keywords=", ".join(topic_keywords),
            ),
        )
