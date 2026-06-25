from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from sqlalchemy.orm import Session

from academicflow.processing.agents.contradiction_agent import (
    DEFAULT_SIMILARITY_THRESHOLD,
    SIMILARITY_THRESHOLD_MAX,
    SIMILARITY_THRESHOLD_MIN,
    resolve_contradiction_threshold,
)
from academicflow.processing.skills.gemini import (
    AVAILABLE_GEMINI_MODELS,
    DEFAULT_MODEL,
    DEFAULT_TEMPERATURE,
    TEMPERATURE_MAX,
    resolve_gemini_model,
    resolve_gemini_temperature,
)
from academicflow.processing.skills.triage_skill import TriageResult, TriageSkill
from academicflow.storage.repositories import (
    CONTRADICTION_SIMILARITY_THRESHOLD_KEY,
    GEMINI_MODEL_KEY,
    GEMINI_TEMPERATURE_KEY,
    SettingsRepository,
)


def test_default_includes_flash_lite_first() -> None:
    assert AVAILABLE_GEMINI_MODELS[0] == DEFAULT_MODEL == "gemini-3.1-flash-lite"


def test_resolve_without_session_uses_env_or_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    assert resolve_gemini_model() == DEFAULT_MODEL

    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.1-pro-preview")
    assert resolve_gemini_model() == "gemini-3.1-pro-preview"


def test_resolve_prefers_db_setting_over_env(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.1-pro-preview")
    SettingsRepository(db_session).set(GEMINI_MODEL_KEY, "gemini-3-flash")

    assert resolve_gemini_model(db_session) == "gemini-3-flash"


def test_resolve_falls_back_to_env_when_setting_absent(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.1-pro-preview")

    assert resolve_gemini_model(db_session) == "gemini-3.1-pro-preview"


def test_skill_uses_explicit_model_argument() -> None:
    response = MagicMock()
    response.parsed = TriageResult(is_relevant=True, reason="ok", confidence=0.9)
    client = MagicMock()
    client.models.generate_content.return_value = response

    skill = TriageSkill(client=client, model="gemini-3-flash")
    skill.triage(topic_name="t", topic_keywords=["k"], pdf=b"%PDF")

    assert client.models.generate_content.call_args.kwargs["model"] == "gemini-3-flash"


def test_resolve_temperature_default_is_zero(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_TEMPERATURE", raising=False)
    assert resolve_gemini_temperature() == DEFAULT_TEMPERATURE == 0.0


def test_resolve_temperature_prefers_db_setting_over_env(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_TEMPERATURE", "0.9")
    SettingsRepository(db_session).set(GEMINI_TEMPERATURE_KEY, "0.4")

    assert resolve_gemini_temperature(db_session) == 0.4


def test_resolve_temperature_falls_back_to_env(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_TEMPERATURE", "0.7")

    assert resolve_gemini_temperature(db_session) == 0.7


def test_resolve_temperature_clamps_out_of_range(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GEMINI_TEMPERATURE", raising=False)
    SettingsRepository(db_session).set(GEMINI_TEMPERATURE_KEY, "99.0")

    assert resolve_gemini_temperature(db_session) == TEMPERATURE_MAX


def test_resolve_temperature_ignores_malformed_setting(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("GEMINI_TEMPERATURE", raising=False)
    SettingsRepository(db_session).set(GEMINI_TEMPERATURE_KEY, "not-a-float")

    assert resolve_gemini_temperature(db_session) == DEFAULT_TEMPERATURE


def test_skill_forwards_temperature_to_config() -> None:
    response = MagicMock()
    response.parsed = TriageResult(is_relevant=True, reason="ok", confidence=0.9)
    client = MagicMock()
    client.models.generate_content.return_value = response

    skill = TriageSkill(client=client, model="gemini-3-flash", temperature=0.3)
    skill.triage(topic_name="t", topic_keywords=["k"], pdf=b"%PDF")

    config = client.models.generate_content.call_args.kwargs["config"]
    assert config.temperature == 0.3


def test_resolve_contradiction_threshold_default_is_085(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CONTRADICTION_SIMILARITY_THRESHOLD", raising=False)
    assert resolve_contradiction_threshold() == DEFAULT_SIMILARITY_THRESHOLD == 0.85


def test_resolve_contradiction_threshold_prefers_db_setting_over_env(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CONTRADICTION_SIMILARITY_THRESHOLD", "0.95")
    SettingsRepository(db_session).set(CONTRADICTION_SIMILARITY_THRESHOLD_KEY, "0.70")

    assert resolve_contradiction_threshold(db_session) == 0.70


def test_resolve_contradiction_threshold_falls_back_to_env(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CONTRADICTION_SIMILARITY_THRESHOLD", "0.78")

    assert resolve_contradiction_threshold(db_session) == 0.78


def test_resolve_contradiction_threshold_clamps_out_of_range(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CONTRADICTION_SIMILARITY_THRESHOLD", raising=False)
    SettingsRepository(db_session).set(CONTRADICTION_SIMILARITY_THRESHOLD_KEY, "9.0")

    assert resolve_contradiction_threshold(db_session) == SIMILARITY_THRESHOLD_MAX

    SettingsRepository(db_session).set(CONTRADICTION_SIMILARITY_THRESHOLD_KEY, "0.10")

    assert resolve_contradiction_threshold(db_session) == SIMILARITY_THRESHOLD_MIN


def test_resolve_contradiction_threshold_ignores_malformed_setting(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("CONTRADICTION_SIMILARITY_THRESHOLD", raising=False)
    SettingsRepository(db_session).set(
        CONTRADICTION_SIMILARITY_THRESHOLD_KEY, "not-a-float"
    )

    assert resolve_contradiction_threshold(db_session) == DEFAULT_SIMILARITY_THRESHOLD


def test_skill_defaults_temperature_to_zero_when_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_TEMPERATURE", raising=False)
    response = MagicMock()
    response.parsed = TriageResult(is_relevant=True, reason="ok", confidence=0.9)
    client = MagicMock()
    client.models.generate_content.return_value = response

    skill = TriageSkill(client=client, model="gemini-3-flash")
    skill.triage(topic_name="t", topic_keywords=["k"], pdf=b"%PDF")

    config = client.models.generate_content.call_args.kwargs["config"]
    assert config.temperature == 0.0
