from __future__ import annotations

from collections.abc import Callable
from types import SimpleNamespace

import pytest
from google.genai.errors import ClientError, ServerError

from academicflow.processing.embeddings import (
    DEFAULT_OUTPUT_DIMENSIONALITY,
    DEFAULT_TASK_TYPE,
    FALLBACK_EMBEDDING_MODEL,
    embed_text,
    embed_texts,
    resolve_embedding_model,
)
from academicflow.processing.gemini_retry import RETRY_MAX_ATTEMPTS


class FakeGeminiModels:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    def embed_content(self, model: str, contents, config):
        self.calls.append(
            {
                "model": model,
                "contents": contents,
                "task_type": config.task_type,
                "output_dimensionality": config.output_dimensionality,
            }
        )
        return SimpleNamespace(
            embeddings=[SimpleNamespace(values=[float(len(contents)), 0.0])]
        )


class FakeGeminiClient:
    def __init__(self) -> None:
        self.models = FakeGeminiModels()


def test_embed_text_uses_injected_client_and_defaults() -> None:
    c = FakeGeminiClient()
    vec = embed_text("hello", client=c)  # type: ignore[arg-type]
    assert vec == [5.0, 0.0]
    assert len(c.models.calls) == 1
    call = c.models.calls[0]
    assert call["model"] == FALLBACK_EMBEDDING_MODEL
    assert call["contents"] == "hello"
    assert call["task_type"] == DEFAULT_TASK_TYPE
    assert call["output_dimensionality"] == DEFAULT_OUTPUT_DIMENSIONALITY


def test_embed_texts_empty_returns_empty() -> None:
    c = FakeGeminiClient()
    assert embed_texts([], client=c) == []  # type: ignore[arg-type]
    assert c.models.calls == []


def test_embed_texts_one_call_per_text_preserves_order() -> None:
    c = FakeGeminiClient()
    texts = [f"t{i}" for i in range(5)]
    vecs = embed_texts(texts, client=c, inter_call_sleep=0)  # type: ignore[arg-type]
    assert len(vecs) == 5
    assert [v[0] for v in vecs] == [2.0, 2.0, 2.0, 2.0, 2.0]
    assert len(c.models.calls) == 5
    assert [call["contents"] for call in c.models.calls] == texts


def _rate_limit_error() -> ClientError:
    return ClientError(
        429,
        {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "quota"}},
    )


def _service_unavailable_error() -> ServerError:
    return ServerError(
        503,
        {"error": {"code": 503, "status": "UNAVAILABLE", "message": "unavailable"}},
    )


class FlakyGeminiModels(FakeGeminiModels):
    def __init__(
        self,
        fail_times: int,
        error_factory: Callable[[], Exception] = _rate_limit_error,
    ) -> None:
        super().__init__()
        self._remaining = fail_times
        self._error_factory = error_factory

    def embed_content(self, model: str, contents, config):  # type: ignore[override]
        if self._remaining > 0:
            self._remaining -= 1
            raise self._error_factory()
        return super().embed_content(model, contents, config)


class FlakyGeminiClient:
    def __init__(
        self,
        fail_times: int,
        error_factory: Callable[[], Exception] = _rate_limit_error,
    ) -> None:
        self.models = FlakyGeminiModels(fail_times, error_factory)


def test_embed_text_retries_on_429_then_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(
        "academicflow.processing.gemini_retry.time.sleep", sleeps.append
    )
    logs: list[str] = []
    c = FlakyGeminiClient(fail_times=2)
    vec = embed_text("hi", client=c, log=logs.append)  # type: ignore[arg-type]
    assert vec == [2.0, 0.0]
    assert sleeps == [10.0, 20.0]
    assert len(logs) == 2 and "429" in logs[0]


def test_embed_text_retries_on_503_then_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(
        "academicflow.processing.gemini_retry.time.sleep", sleeps.append
    )
    logs: list[str] = []
    c = FlakyGeminiClient(fail_times=2, error_factory=_service_unavailable_error)
    vec = embed_text("hi", client=c, log=logs.append)  # type: ignore[arg-type]
    assert vec == [2.0, 0.0]
    assert sleeps == [10.0, 20.0]
    assert len(logs) == 2 and "503" in logs[0]


def test_embed_text_gives_up_after_max_attempts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        "academicflow.processing.gemini_retry.time.sleep", lambda _s: None
    )
    c = FlakyGeminiClient(fail_times=RETRY_MAX_ATTEMPTS + 5)
    with pytest.raises(ClientError):
        embed_text("hi", client=c, log=lambda _m: None)  # type: ignore[arg-type]
    assert c.models._remaining == 5


def test_embed_texts_inter_call_sleep_between_items(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr("academicflow.processing.embeddings.time.sleep", sleeps.append)
    c = FakeGeminiClient()
    embed_texts(["a", "b", "c"], client=c, inter_call_sleep=0.5)  # type: ignore[arg-type]
    assert sleeps == [0.5, 0.5]


def test_non_retryable_error_is_not_retried(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        "academicflow.processing.gemini_retry.time.sleep", lambda _s: None
    )

    class AlwaysBoom:
        def embed_content(self, **_kw):
            raise ClientError(
                400, {"error": {"code": 400, "status": "INVALID_ARGUMENT"}}
            )

    class C:
        models = AlwaysBoom()

    with pytest.raises(ClientError):
        embed_text("hi", client=C(), log=lambda _m: None)  # type: ignore[arg-type]


def test_resolve_embedding_model_defaults_to_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("GEMINI_EMBEDDING_MODEL", raising=False)
    assert resolve_embedding_model() == FALLBACK_EMBEDDING_MODEL


def test_resolve_embedding_model_honours_env_override(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-3-preview")
    assert resolve_embedding_model() == "gemini-embedding-3-preview"


def test_embed_text_picks_up_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-3-preview")
    c = FakeGeminiClient()
    embed_text("hello", client=c)  # type: ignore[arg-type]
    assert c.models.calls[0]["model"] == "gemini-embedding-3-preview"


def test_embed_texts_picks_up_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "gemini-embedding-3-preview")
    c = FakeGeminiClient()
    embed_texts(["a", "b"], client=c, inter_call_sleep=0)  # type: ignore[arg-type]
    assert [call["model"] for call in c.models.calls] == [
        "gemini-embedding-3-preview",
        "gemini-embedding-3-preview",
    ]


def test_embed_text_explicit_model_kwarg_wins_over_env(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GEMINI_EMBEDDING_MODEL", "from-env")
    c = FakeGeminiClient()
    embed_text("hi", model="explicit-kwarg", client=c)  # type: ignore[arg-type]
    assert c.models.calls[0]["model"] == "explicit-kwarg"
