from __future__ import annotations

import time

import pytest

from academicflow.processing import gemini_observability as obs
from academicflow.processing.gemini_observability import (
    GeminiCallRecord,
    current_context,
    gemini_context,
    measured_call,
)


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> list[GeminiCallRecord]:
    records: list[GeminiCallRecord] = []
    monkeypatch.setattr(obs, "_observer", records.append)
    return records


def test_gemini_context_attaches_topic_and_paper(
    captured: list[GeminiCallRecord],
) -> None:
    with (
        gemini_context(topic_id=7, paper_id=99),
        measured_call(skill_class="TriageSkill", model="gemini-3.1-flash-lite"),
    ):
        pass
    assert len(captured) == 1
    assert captured[0].topic_id == 7
    assert captured[0].paper_id == 99
    assert captured[0].success is True
    assert captured[0].error_message is None


def test_gemini_context_nests_and_overrides(captured: list[GeminiCallRecord]) -> None:
    with gemini_context(topic_id=1):
        with gemini_context(paper_id=2):
            assert current_context() == {"topic_id": 1, "paper_id": 2}
            with measured_call(skill_class="X", model="m"):
                pass
        assert current_context() == {"topic_id": 1}
    assert captured[0].topic_id == 1
    assert captured[0].paper_id == 2


def test_measured_call_records_failure_and_reraises(
    captured: list[GeminiCallRecord],
) -> None:
    with (
        pytest.raises(RuntimeError, match="boom"),
        measured_call(skill_class="ExtractionSkill", model="m"),
    ):
        raise RuntimeError("boom")
    assert len(captured) == 1
    assert captured[0].success is False
    assert captured[0].error_message and "RuntimeError" in captured[0].error_message
    assert "boom" in captured[0].error_message


def test_measured_call_pulls_token_usage_from_capture(
    captured: list[GeminiCallRecord],
) -> None:
    class _FakeUsage:
        prompt_token_count = 17
        candidates_token_count = 13
        total_token_count = 30

    class _FakeResponse:
        usage_metadata = _FakeUsage()

    capture: list[object] = []
    with measured_call(
        skill_class="ExtractionSkill",
        model="m",
        capture_response=capture,
    ):
        capture.append(_FakeResponse())

    assert captured[0].prompt_tokens == 17
    assert captured[0].output_tokens == 13
    assert captured[0].total_tokens == 30


def test_measured_call_handles_missing_usage_metadata(
    captured: list[GeminiCallRecord],
) -> None:
    capture: list[object] = [object()]
    with measured_call(
        skill_class="embed_text",
        model="gemini-embedding-2-preview",
        capture_response=capture,
    ):
        pass
    assert captured[0].prompt_tokens is None
    assert captured[0].total_tokens is None


def test_emit_swallows_observer_exceptions(monkeypatch: pytest.MonkeyPatch) -> None:
    def _exploding(_: GeminiCallRecord) -> None:
        raise RuntimeError("logger died")

    monkeypatch.setattr(obs, "_observer", _exploding)

    with measured_call(skill_class="X", model="m"):
        pass


def test_latency_ms_is_at_least_one(captured: list[GeminiCallRecord]) -> None:
    with measured_call(skill_class="X", model="m"):
        time.sleep(0.002)
    assert captured[0].latency_ms >= 1


def test_capture_trace_persists_prompt_and_response(
    captured: list[GeminiCallRecord],
) -> None:
    trace: dict[str, str] = {"prompt": "system says...", "response": '{"ok": true}'}
    with measured_call(skill_class="ExtractionSkill", model="m", capture_trace=trace):
        pass
    assert captured[0].prompt_text == "system says..."
    assert captured[0].response_text == '{"ok": true}'


def test_capture_trace_defaults_to_none(
    captured: list[GeminiCallRecord],
) -> None:
    with measured_call(skill_class="TriageSkill", model="m"):
        pass
    assert captured[0].prompt_text is None
    assert captured[0].response_text is None


def test_trace_full_enabled_reads_env_flag(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from academicflow.processing.gemini_observability import trace_full_enabled

    monkeypatch.delenv("GEMINI_TRACE_FULL", raising=False)
    assert trace_full_enabled() is False

    for truthy in ("1", "true", "yes", "TRUE"):
        monkeypatch.setenv("GEMINI_TRACE_FULL", truthy)
        assert trace_full_enabled() is True

    for falsey in ("0", "false", "no", ""):
        monkeypatch.setenv("GEMINI_TRACE_FULL", falsey)
        assert trace_full_enabled() is False
