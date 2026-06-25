from __future__ import annotations

from collections.abc import Callable

from pydantic import BaseModel

from academicflow.processing.skills.extraction_skill import (
    ExtractionResult,
    ExtractionSkill,
)
from academicflow.processing.skills.gemini_files import GeminiFileRef
from academicflow.processing.skills.triage_skill import TriageResult, TriageSkill
from academicflow.processing.skills.triage_text_skill import TriageTextSkill
from academicflow.storage.models import SynthesisEntry
from academicflow.storage.repositories import SynthesisRepository

TRIAGE_TEXT_CONFIDENCE_THRESHOLD = 0.8


class ExtractionAgentResult(BaseModel):
    triage: TriageResult
    triage_stage: str = "pdf"
    extraction: ExtractionResult | None = None
    attempts: int = 0
    saved_synthesis_id: int | None = None
    reused: bool = False


class ExtractionAgent:
    def __init__(
        self,
        triage: TriageSkill,
        extraction: ExtractionSkill,
        synthesis_repo: SynthesisRepository,
        confidence_threshold: float = 0.7,
        max_retries: int = 1,
        triage_text: TriageTextSkill | None = None,
        triage_text_threshold: float = TRIAGE_TEXT_CONFIDENCE_THRESHOLD,
    ) -> None:
        self._triage = triage
        self._triage_text = triage_text
        self._triage_text_threshold = triage_text_threshold
        self._extraction = extraction
        self._repo = synthesis_repo
        self._threshold = confidence_threshold
        self._max_retries = max_retries

    def run(
        self,
        *,
        topic_name: str,
        topic_keywords: list[str],
        paper_id: int,
        paper_title: str,
        paper_abstract: str,
        pdf: bytes | GeminiFileRef | Callable[[], bytes | GeminiFileRef],
    ) -> ExtractionAgentResult:
        pdf_ref: bytes | GeminiFileRef | None = None

        def _resolve_pdf() -> bytes | GeminiFileRef:
            nonlocal pdf_ref
            if pdf_ref is None:
                pdf_ref = pdf() if callable(pdf) else pdf
            return pdf_ref

        triage_stage = "pdf"
        triage: TriageResult | None = None
        if self._triage_text is not None:
            text_triage = self._triage_text.triage(
                topic_name=topic_name,
                topic_keywords=topic_keywords,
                paper_title=paper_title,
                paper_abstract=paper_abstract,
            )
            if text_triage.confidence >= self._triage_text_threshold:
                triage = text_triage
                triage_stage = "text"
        if triage is None:
            triage = self._triage.triage(
                topic_name=topic_name,
                topic_keywords=topic_keywords,
                pdf=_resolve_pdf(),
            )
            triage_stage = "pdf"
        if not triage.is_relevant:
            return ExtractionAgentResult(triage=triage, triage_stage=triage_stage)

        existing: SynthesisEntry | None = self._repo.get_by_paper_id(paper_id)
        if existing is not None:
            return ExtractionAgentResult(
                triage=triage,
                triage_stage=triage_stage,
                extraction=None,
                attempts=0,
                saved_synthesis_id=existing.id,
                reused=True,
            )

        resolved_pdf = _resolve_pdf()
        extraction = self._extraction.extract(
            topic_name=topic_name,
            topic_keywords=topic_keywords,
            pdf=resolved_pdf,
        )
        attempts = 1

        while extraction.confidence < self._threshold and attempts <= self._max_retries:
            extraction = self._extraction.extract(
                topic_name=topic_name,
                topic_keywords=topic_keywords,
                pdf=resolved_pdf,
            )
            attempts += 1

        entry: SynthesisEntry = self._repo.upsert_for_paper(
            paper_id=paper_id,
            methodology=extraction.methodology,
            findings=extraction.findings,
            limitations=extraction.limitations,
            confidence_score=extraction.confidence,
        )

        return ExtractionAgentResult(
            triage=triage,
            triage_stage=triage_stage,
            extraction=extraction,
            attempts=attempts,
            saved_synthesis_id=entry.id,
        )
