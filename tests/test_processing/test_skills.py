from __future__ import annotations

from datetime import UTC
from unittest.mock import MagicMock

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
from academicflow.processing.skills.triage_text_skill import TriageTextSkill


def _fake_genai_client(parsed_obj: object) -> MagicMock:
    response = MagicMock()
    response.parsed = parsed_obj
    response.text = "<unused for the success path>"
    client = MagicMock()
    client.models.generate_content.return_value = response
    return client


def test_triage_returns_result_and_sends_pdf_bytes_to_gemini() -> None:
    fake = _fake_genai_client(
        TriageResult(is_relevant=True, reason="benchmark for LLM eval", confidence=0.92)
    )
    skill = TriageSkill(client=fake)

    out = skill.triage(
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation"],
        pdf=b"%PDF-1.4\n...",
    )

    assert out.is_relevant is True
    assert out.confidence == pytest.approx(0.92)

    kwargs = fake.models.generate_content.call_args.kwargs
    assert kwargs["model"] == "gemini-3.1-flash-lite"
    pdf_part, prompt_text = kwargs["contents"]
    assert pdf_part.inline_data.mime_type == "application/pdf"
    assert pdf_part.inline_data.data == b"%PDF-1.4\n..."
    assert "LLM Evaluation" in prompt_text
    assert "llm, evaluation" in prompt_text
    assert kwargs["config"].response_schema is TriageResult


def test_triage_prompt_loaded_from_file() -> None:
    skill = TriageSkill(client=_fake_genai_client(MagicMock()))
    assert "Triage Skill v3" in skill._prompt


def test_triage_text_returns_result_and_sends_title_abstract_to_gemini() -> None:
    fake = _fake_genai_client(
        TriageResult(
            is_relevant=True, reason="abstract names the benchmark", confidence=0.93
        )
    )
    skill = TriageTextSkill(client=fake)

    out = skill.triage(
        topic_name="LLM Evaluation",
        topic_keywords=["llm", "evaluation"],
        paper_title="A New Benchmark for LLM Reasoning",
        paper_abstract="We introduce a benchmark covering 12 reasoning tasks ...",
    )

    assert out.is_relevant is True
    assert out.confidence == pytest.approx(0.93)

    kwargs = fake.models.generate_content.call_args.kwargs
    assert kwargs["model"] == "gemini-3.1-flash-lite"
    system, user = kwargs["contents"]
    assert "LLM Evaluation" in system
    assert "llm, evaluation" in system
    assert "A New Benchmark for LLM Reasoning" in user
    assert "benchmark covering 12 reasoning tasks" in user
    assert kwargs["config"].response_schema is TriageResult


def test_triage_text_prompt_loaded_from_file() -> None:
    skill = TriageTextSkill(client=_fake_genai_client(MagicMock()))
    assert "Triage Skill (text-only) v2" in skill._prompt


def test_triage_with_file_ref_sends_uri_part_not_inline_bytes() -> None:
    from datetime import datetime

    from academicflow.processing.skills.gemini_files import GeminiFileRef

    fake = _fake_genai_client(
        TriageResult(is_relevant=True, reason="ok", confidence=0.9)
    )
    skill = TriageSkill(client=fake)
    ref = GeminiFileRef(
        uri="https://generativelanguage.googleapis.com/v1beta/files/x",
        name="files/x",
        mime_type="application/pdf",
        uploaded_at=datetime.now(UTC),
    )

    skill.triage(topic_name="t", topic_keywords=["k"], pdf=ref)

    pdf_part, _prompt = fake.models.generate_content.call_args.kwargs["contents"]
    assert pdf_part.file_data.file_uri == ref.uri
    assert pdf_part.file_data.mime_type == "application/pdf"
    assert pdf_part.inline_data is None


def test_extraction_returns_result_and_sends_pdf_to_gemini() -> None:
    fake = _fake_genai_client(
        ExtractionResult(
            methodology="DPO on 7B model with 50k pairs.",
            findings="+4.2 win-rate over SFT on AlpacaEval.",
            limitations="Reader-identified: single base model.",
            confidence=0.81,
        )
    )
    skill = ExtractionSkill(client=fake)

    out = skill.extract(
        topic_name="RLHF",
        topic_keywords=["rlhf", "dpo"],
        pdf=b"%PDF-1.4\nbody",
    )

    assert "DPO" in out.methodology
    assert out.confidence == pytest.approx(0.81)

    kwargs = fake.models.generate_content.call_args.kwargs
    assert kwargs["config"].response_schema is ExtractionResult
    pdf_part, prompt_text = kwargs["contents"]
    assert pdf_part.inline_data.data == b"%PDF-1.4\nbody"
    assert "RLHF" in prompt_text


def test_contradiction_arbitrates_via_gemini_with_thinking_medium() -> None:
    fake = _fake_genai_client(
        ContradictionResult(
            is_contradiction=False,
            description="Different evaluation regimes; compatible.",
            confidence=0.7,
        )
    )
    skill = ContradictionSkill(client=fake)

    out = skill.arbitrate(
        finding_a="Method X improves accuracy by 5 points on benchmark A.",
        finding_b="Method X degrades calibration on out-of-domain data.",
        paper_a_title="Paper A",
        paper_b_title="Paper B",
    )

    assert out.is_contradiction is False
    assert out.confidence == pytest.approx(0.7)

    kwargs = fake.models.generate_content.call_args.kwargs
    assert kwargs["model"] == "gemini-3.1-flash-lite"
    system_prompt, user_content = kwargs["contents"]
    assert "Contradiction Skill" in system_prompt
    assert "Paper A" in user_content
    assert "Paper B" in user_content
    assert kwargs["config"].response_schema is ContradictionResult
    assert kwargs["config"].thinking_config is not None
    assert (
        str(kwargs["config"].thinking_config.thinking_level).lower().endswith("medium")
    )


def test_gemini_skill_without_prompt_file_raises() -> None:
    class Broken(TriageSkill):
        prompt_file = ""

    with pytest.raises(ValueError, match="prompt_file"):
        Broken(client=_fake_genai_client(MagicMock()))


def test_gemini_skill_without_response_model_raises() -> None:
    class Broken(TriageSkill):
        response_model = None

    with pytest.raises(ValueError, match="response_model"):
        Broken(client=_fake_genai_client(MagicMock()))


def test_gemini_skill_raises_when_response_does_not_parse() -> None:
    response = MagicMock()
    response.parsed = None
    response.text = "not json"
    fake = MagicMock()
    fake.models.generate_content.return_value = response

    skill = TriageSkill(client=fake)
    with pytest.raises(RuntimeError, match="did not parse"):
        skill.triage(topic_name="t", topic_keywords=["k"], pdf=b"%PDF-1.4")


def test_gemini_skill_falls_back_to_text_when_parsed_is_none() -> None:
    import json

    response = MagicMock()
    response.parsed = None
    response.text = json.dumps(
        {
            "is_relevant": True,
            "reason": "benchmark for LLM eval",
            "confidence": 0.91,
        }
    )
    fake = MagicMock()
    fake.models.generate_content.return_value = response

    out = TriageSkill(client=fake).triage(
        topic_name="t", topic_keywords=["k"], pdf=b"%PDF-1.4"
    )

    assert out.is_relevant is True
    assert out.confidence == pytest.approx(0.91)


def test_gemini_skill_raises_when_response_text_is_empty() -> None:
    response = MagicMock()
    response.parsed = None
    response.text = ""
    fake = MagicMock()
    fake.models.generate_content.return_value = response

    with pytest.raises(RuntimeError, match="empty response"):
        TriageSkill(client=fake).triage(
            topic_name="t", topic_keywords=["k"], pdf=b"%PDF-1.4"
        )


def test_gemini_skill_retries_transient_error_then_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from google.genai.errors import ClientError

    monkeypatch.setattr(
        "academicflow.processing.gemini_retry.time.sleep", lambda _s: None
    )
    response = MagicMock()
    response.parsed = TriageResult(is_relevant=True, reason="r", confidence=0.9)
    response.text = "<unused>"
    fake = MagicMock()
    fake.models.generate_content.side_effect = [
        ClientError(
            429,
            {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "q"}},
        ),
        response,
    ]

    out = TriageSkill(client=fake).triage(
        topic_name="t", topic_keywords=["k"], pdf=b"%PDF-1.4"
    )

    assert out.is_relevant is True
    assert fake.models.generate_content.call_count == 2


def test_gemini_skill_does_not_retry_permanent_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from google.genai.errors import ClientError

    monkeypatch.setattr(
        "academicflow.processing.gemini_retry.time.sleep", lambda _s: None
    )
    fake = MagicMock()
    fake.models.generate_content.side_effect = ClientError(
        400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "bad"}}
    )

    with pytest.raises(ClientError):
        TriageSkill(client=fake).triage(
            topic_name="t", topic_keywords=["k"], pdf=b"%PDF-1.4"
        )

    assert fake.models.generate_content.call_count == 1
