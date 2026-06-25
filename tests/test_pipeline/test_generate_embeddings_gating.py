from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from dagster import build_asset_context
from sqlalchemy.orm import Session

import academicflow.pipeline.assets.processing as processing_assets
from academicflow.pipeline.assets.processing import (
    ExtractionAgentOutcome,
    generate_embeddings,
)
from academicflow.storage.repositories.settings_repository import (
    GEMINI_MODEL_KEY,
    GEMINI_TEMPERATURE_KEY,
    SettingsRepository,
)


def test_generate_embeddings_skips_when_no_relevant_papers() -> None:
    db = MagicMock()
    outcome = ExtractionAgentOutcome(synthesis_ids=[], relevant_paper_ids=[])

    result = generate_embeddings(
        context=build_asset_context(),
        db=db,
        ensure_paper_rows=[101, 102, 103],
        run_extraction_agent=outcome,
    )

    assert result == 0
    db.session.assert_not_called()


def test_generate_embeddings_resolves_skill_config_from_settings(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = SettingsRepository(db_session)
    settings.set(GEMINI_MODEL_KEY, "settings-page-model")
    settings.set(GEMINI_TEMPERATURE_KEY, "0.7")

    captured: dict[str, object] = {}

    class CapturingSkill:
        def __init__(self, model: str | None, temperature: float | None) -> None:
            captured["model"] = model
            captured["temperature"] = temperature

    monkeypatch.setattr(processing_assets, "ChunkingSkill", CapturingSkill)
    monkeypatch.setattr(processing_assets, "default_gemini_client", MagicMock())

    db = MagicMock()
    db.session.return_value.__enter__.return_value = db_session
    outcome = ExtractionAgentOutcome(relevant_paper_ids=[999_999], topic_id=1)

    result = generate_embeddings(
        context=build_asset_context(),
        db=db,
        ensure_paper_rows=[999_999],
        run_extraction_agent=outcome,
    )

    assert result == 0
    assert captured == {"model": "settings-page-model", "temperature": 0.7}


def test_generate_embeddings_skips_when_outcome_empty_and_input_empty() -> None:
    db = MagicMock()
    outcome = ExtractionAgentOutcome()

    result = generate_embeddings(
        context=build_asset_context(),
        db=db,
        ensure_paper_rows=[],
        run_extraction_agent=outcome,
    )

    assert result == 0
    db.session.assert_not_called()
