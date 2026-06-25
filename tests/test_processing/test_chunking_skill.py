from __future__ import annotations

from unittest.mock import MagicMock

import pytest

from academicflow.processing.skills.chunking_skill import (
    ChunkingResult,
    ChunkingSkill,
    ChunkSection,
)


def _fake_genai_client(parsed_obj: object) -> MagicMock:
    response = MagicMock()
    response.parsed = parsed_obj
    response.text = "<unused>"
    client = MagicMock()
    client.models.generate_content.return_value = response
    return client


def test_chunking_returns_sections_and_sends_pdf_to_gemini() -> None:
    parsed = ChunkingResult(
        sections=[
            ChunkSection(
                name="Introduction", paragraphs=["intro para 1", "intro para 2"]
            ),
            ChunkSection(name="Methods", paragraphs=["methods para 1"]),
        ],
        confidence=0.88,
    )
    fake = _fake_genai_client(parsed)
    skill = ChunkingSkill(client=fake)

    out = skill.chunk(pdf=b"%PDF-1.4\n...")

    assert len(out.sections) == 2
    assert out.confidence == pytest.approx(0.88)

    kwargs = fake.models.generate_content.call_args.kwargs
    assert kwargs["config"].response_schema is ChunkingResult
    pdf_part, prompt_text = kwargs["contents"]
    assert pdf_part.inline_data.data == b"%PDF-1.4\n..."
    assert "Chunking Skill" in prompt_text


def test_flatten_yields_section_paragraph_tuples_in_order() -> None:
    result = ChunkingResult(
        sections=[
            ChunkSection(name="Intro", paragraphs=["a", "b"]),
            ChunkSection(name="Methods", paragraphs=["c"]),
        ],
        confidence=0.9,
    )

    tuples = result.flatten()

    assert tuples == [
        ("Intro", "a"),
        ("Intro", "b"),
        ("Methods", "c"),
    ]


def test_overlong_section_name_is_truncated_not_rejected() -> None:
    long_name = "Lemma 2 (Bounds of minimum clause aggregation). " + "x" * 400
    section = ChunkSection(name=long_name, paragraphs=["p"])

    assert len(section.name) == 200
    assert section.name.endswith("…")
    assert section.name.startswith("Lemma 2")


def test_section_name_at_limit_is_unchanged() -> None:
    exact = "y" * 200
    assert ChunkSection(name=exact, paragraphs=[]).name == exact


def test_flatten_drops_blank_paragraphs() -> None:
    result = ChunkingResult(
        sections=[
            ChunkSection(name="Intro", paragraphs=["", "real text", "   "]),
        ],
        confidence=0.5,
    )

    assert result.flatten() == [("Intro", "real text")]
