from __future__ import annotations

import logging
import os
import time
from typing import Protocol

from google import genai
from google.genai import types

from academicflow.processing.gemini_observability import measured_call
from academicflow.processing.gemini_retry import LogFn, call_with_retry

FALLBACK_EMBEDDING_MODEL = "gemini-embedding-2-preview"


def resolve_embedding_model() -> str:
    return os.environ.get("GEMINI_EMBEDDING_MODEL", FALLBACK_EMBEDDING_MODEL)


DEFAULT_OUTPUT_DIMENSIONALITY = 768
DEFAULT_TASK_TYPE = "SEMANTIC_SIMILARITY"
INTER_CALL_SLEEP = 0.5

_log = logging.getLogger(__name__)


class EmbedFn(Protocol):
    def __call__(self, text: str) -> list[float]: ...


def default_embeddings_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set — embeddings (gemini-embedding-2-preview) "
            "cannot run without it. Set it in `.env` and your shell."
        )
    return genai.Client(api_key=api_key)


def _config(output_dimensionality: int, task_type: str) -> types.EmbedContentConfig:
    return types.EmbedContentConfig(
        task_type=task_type,
        output_dimensionality=output_dimensionality,
    )


def _embed_with_retry(
    client: genai.Client,
    model: str,
    text: str,
    cfg: types.EmbedContentConfig,
    *,
    log: LogFn,
) -> list[float]:

    def _once() -> list[float]:
        response = client.models.embed_content(model=model, contents=text, config=cfg)
        embeddings = response.embeddings
        if not embeddings or embeddings[0].values is None:
            raise RuntimeError("Gemini returned an empty embedding response")
        return list(embeddings[0].values)

    return call_with_retry(_once, log=log, what="Gemini embeddings")


def embed_text(
    text: str,
    model: str | None = None,
    client: genai.Client | None = None,
    output_dimensionality: int = DEFAULT_OUTPUT_DIMENSIONALITY,
    task_type: str = DEFAULT_TASK_TYPE,
    log: LogFn | None = None,
) -> list[float]:
    resolved_model = model or resolve_embedding_model()
    c = client or default_embeddings_client()
    with measured_call(skill_class="embed_text", model=resolved_model):
        return _embed_with_retry(
            c,
            resolved_model,
            text,
            _config(output_dimensionality, task_type),
            log=log or _log.warning,
        )


def embed_texts(
    texts: list[str],
    model: str | None = None,
    client: genai.Client | None = None,
    output_dimensionality: int = DEFAULT_OUTPUT_DIMENSIONALITY,
    task_type: str = DEFAULT_TASK_TYPE,
    log: LogFn | None = None,
    inter_call_sleep: float = INTER_CALL_SLEEP,
) -> list[list[float]]:
    if not texts:
        return []
    resolved_model = model or resolve_embedding_model()
    c = client or default_embeddings_client()
    cfg = _config(output_dimensionality, task_type)
    log_fn = log or _log.warning
    out: list[list[float]] = []
    for idx, text in enumerate(texts):
        with measured_call(skill_class="embed_texts", model=resolved_model):
            out.append(_embed_with_retry(c, resolved_model, text, cfg, log=log_fn))
        if inter_call_sleep > 0 and idx < len(texts) - 1:
            time.sleep(inter_call_sleep)
    return out
