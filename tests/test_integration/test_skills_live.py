from __future__ import annotations

import os
from pathlib import Path

import pytest

from academicflow.processing.skills.contradiction_skill import (
    ContradictionResult,
    ContradictionSkill,
)
from academicflow.processing.skills.extraction_skill import (
    ExtractionResult,
    ExtractionSkill,
)
from academicflow.processing.skills.triage_skill import TriageResult, TriageSkill

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module", autouse=True)
def _require_gemini() -> None:
    if not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
        pytest.skip("GEMINI_API_KEY not set; skipping live Gemini tests")


def _sample_pdf_bytes() -> bytes:
    candidates = [
        Path("tests/fixtures/sample.pdf"),
        Path("pdf_storage").glob("*.pdf"),
    ]
    for c in candidates:
        if isinstance(c, Path) and c.exists():
            return c.read_bytes()
        try:
            first = next(iter(c))
            return first.read_bytes()
        except (StopIteration, TypeError):
            continue
    pytest.skip("No sample PDF available for live Gemini skills test")


def test_triage_real_gemini() -> None:
    skill = TriageSkill()
    out = skill.triage(
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation", "benchmark"],
        pdf=_sample_pdf_bytes(),
    )
    assert isinstance(out, TriageResult)
    assert 0.0 <= out.confidence <= 1.0
    assert 5 < len(out.reason) <= 400


def test_extraction_real_gemini() -> None:
    skill = ExtractionSkill()
    out = skill.extract(
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation"],
        pdf=_sample_pdf_bytes(),
    )
    assert isinstance(out, ExtractionResult)
    assert 0.0 <= out.confidence <= 1.0
    assert len(out.methodology) > 10
    assert len(out.findings) > 10


def test_contradiction_real_gemini_thinking_mode() -> None:
    skill = ContradictionSkill()
    out = skill.arbitrate(
        finding_a=(
            "On the AlpacaEval benchmark, method X improves win-rate by "
            "+4.2 points over the SFT baseline."
        ),
        finding_b=(
            "On the AlpacaEval benchmark, method X shows no statistically "
            "significant improvement over the SFT baseline."
        ),
        paper_a_title="Paper A",
        paper_b_title="Paper B",
    )
    assert isinstance(out, ContradictionResult)
    assert 0.0 <= out.confidence <= 1.0
    assert 5 < len(out.description) <= 600
