from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from academicflow.ingestion.categories import ALL_CATEGORIES
from academicflow.ingestion.keywords import normalize_keywords
from academicflow.processing.skills.topic_extraction_skill import (
    TopicExtractionSkill,
    TopicSuggestion,
)


def _fake_genai_client(parsed_obj: object) -> MagicMock:
    response = MagicMock()
    response.parsed = parsed_obj
    response.text = "<unused>"
    client = MagicMock()
    client.models.generate_content.return_value = response
    return client


def test_topic_skill_returns_suggestion_and_sends_description_to_gemini() -> None:
    parsed = TopicSuggestion(
        name="Retrieval-Augmented Clinical QA",
        keywords=[
            "retrieval-augmented-generation",
            "clinical-question-answering",
            "hallucination",
            "medical-benchmark",
        ],
        categories=["cs.AI", "cs.CL", "cs.IR"],
        confidence_score=0.86,
    )
    fake = _fake_genai_client(parsed)
    skill = TopicExtractionSkill(client=fake)

    out = skill.extract(
        "I want to track RAG for clinical question answering, especially "
        "hallucination evaluation on medical benchmarks."
    )

    assert out.name == "Retrieval-Augmented Clinical QA"
    assert out.confidence_score == pytest.approx(0.86)
    assert out.categories == ["cs.AI", "cs.CL", "cs.IR"]

    kwargs = fake.models.generate_content.call_args.kwargs
    assert kwargs["config"].response_schema is TopicSuggestion
    system_prompt, user_content = kwargs["contents"]
    assert "Topic Extraction Skill" in system_prompt
    assert "cs.AI" in system_prompt
    assert "stat.ML" in system_prompt
    assert "clinical question answering" in user_content


def test_topic_skill_drops_invalid_category_codes() -> None:
    bogus = "not.a.real.code"
    assert bogus not in ALL_CATEGORIES

    parsed = TopicSuggestion(
        name="LLM Evaluation",
        keywords=["llm", "evaluation", "benchmark"],
        categories=["cs.CL", bogus, "cs.LG"],
        confidence_score=0.9,
    )
    skill = TopicExtractionSkill(client=_fake_genai_client(parsed))

    out = skill.extract("LLM evaluation benchmarks")

    assert out.categories == ["cs.CL", "cs.LG"]


def test_topic_skill_rejects_empty_description() -> None:
    skill = TopicExtractionSkill(client=_fake_genai_client(MagicMock()))
    with pytest.raises(ValueError, match="non-empty description"):
        skill.extract("   ")


def test_topic_suggestion_schema_enforces_keyword_bounds() -> None:
    with pytest.raises(ValueError):
        TopicSuggestion(
            name="x", keywords=["one", "two"], categories=[], confidence_score=0.5
        )
    with pytest.raises(ValueError):
        TopicSuggestion(
            name="x",
            keywords=[f"k{i}" for i in range(9)],
            categories=[],
            confidence_score=0.5,
        )


def test_topic_skill_splits_hyphenated_keywords_from_model() -> None:
    parsed = TopicSuggestion(
        name="LLM Evaluation",
        keywords=[
            "large-language-models",
            "evaluation-benchmark",
            "hallucination",
        ],
        categories=["cs.CL"],
        confidence_score=0.8,
    )
    skill = TopicExtractionSkill(client=_fake_genai_client(parsed))

    out = skill.extract("evaluation of LLMs")

    assert out.keywords == [
        "large language models",
        "evaluation benchmark",
        "hallucination",
    ]


def test_normalize_keywords_is_idempotent_and_dedupes() -> None:
    assert normalize_keywords(["Large-Language-Models", "large language models"]) == [
        "large language models"
    ]
    assert normalize_keywords(["  spaced  out  ", "", "spaced out"]) == ["spaced out"]
    already_clean = ["retrieval augmented generation", "clinical qa"]
    assert normalize_keywords(already_clean) == already_clean


def test_topic_suggestion_schema_enforces_confidence_range() -> None:
    with pytest.raises(ValueError):
        TopicSuggestion(
            name="x",
            keywords=["a", "b", "c"],
            categories=[],
            confidence_score=1.5,
        )
