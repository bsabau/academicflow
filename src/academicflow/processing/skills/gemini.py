from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any, ClassVar, cast

from google import genai
from google.genai import types
from pydantic import BaseModel
from sqlalchemy.orm import Session

from academicflow.processing.gemini_observability import (
    measured_call,
    trace_full_enabled,
)
from academicflow.processing.gemini_retry import call_with_retry
from academicflow.processing.skills.gemini_files import GeminiFileRef
from academicflow.storage.repositories.settings_repository import (
    GEMINI_MODEL_KEY,
    GEMINI_TEMPERATURE_KEY,
    SettingsRepository,
)

_log = logging.getLogger(__name__)

PROMPTS_DIR = Path(__file__).parent / "prompts"
DEFAULT_MODEL = "gemini-3.1-flash-lite"
DEFAULT_TEMPERATURE = 0.0
TEMPERATURE_MIN = 0.0
TEMPERATURE_MAX = 2.0

AVAILABLE_GEMINI_MODELS: tuple[str, ...] = (
    "gemini-3.1-flash-lite",
    "gemini-3-flash",
    "gemini-3.5-flash",
    "gemini-3.1-pro-preview",
)


def resolve_gemini_model(session: Session | None = None) -> str:
    if session is not None:
        configured = SettingsRepository(session).get(GEMINI_MODEL_KEY)
        if configured:
            return configured
    return os.environ.get("GEMINI_MODEL", DEFAULT_MODEL)


def resolve_gemini_temperature(session: Session | None = None) -> float:
    raw: str | None = None
    if session is not None:
        raw = SettingsRepository(session).get(GEMINI_TEMPERATURE_KEY)
    if raw is None:
        raw = os.environ.get("GEMINI_TEMPERATURE")
    if raw is None or raw == "":
        return DEFAULT_TEMPERATURE
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_TEMPERATURE
    return max(TEMPERATURE_MIN, min(TEMPERATURE_MAX, value))


def default_gemini_client() -> genai.Client:
    api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY is not set. Add it to `.env` (and to your shell "
            "for ad-hoc scripts) — the pipeline cannot run without it."
        )
    return genai.Client(api_key=api_key)


class GeminiSkill:
    prompt_file: ClassVar[str] = ""
    response_model: ClassVar[type[BaseModel] | None] = None
    thinking_level: ClassVar[str | None] = None

    def __init__(
        self,
        client: genai.Client | None = None,
        model: str | None = None,
        temperature: float | None = None,
    ) -> None:
        if not self.prompt_file:
            raise ValueError(f"{type(self).__name__} must set prompt_file")
        if self.response_model is None:
            raise ValueError(f"{type(self).__name__} must set response_model")
        self._client = client or default_gemini_client()
        self._model = model or resolve_gemini_model()
        self._temperature = (
            temperature if temperature is not None else resolve_gemini_temperature()
        )
        self._prompt = (PROMPTS_DIR / self.prompt_file).read_text()

    def _config(self) -> types.GenerateContentConfig:
        kwargs: dict[str, Any] = {
            "response_mime_type": "application/json",
            "response_schema": self.response_model,
            "temperature": self._temperature,
        }
        if self.thinking_level is not None:
            kwargs["thinking_config"] = types.ThinkingConfig(
                thinking_level=cast("types.ThinkingLevel", self.thinking_level)
            )
        return types.GenerateContentConfig(**kwargs)

    def _generate(self, contents: list[Any]) -> BaseModel:
        capture: list[Any] = []
        trace: dict[str, str] = {}
        if trace_full_enabled():
            trace["prompt"] = "\n\n".join(c for c in contents if isinstance(c, str))
        with measured_call(
            skill_class=type(self).__name__,
            model=self._model,
            capture_response=capture,
            capture_trace=trace,
        ):
            response = call_with_retry(
                lambda: self._client.models.generate_content(
                    model=self._model,
                    contents=contents,
                    config=self._config(),
                ),
                log=_log.warning,
                what="Gemini inference",
            )
            capture.append(response)
            if trace_full_enabled():
                trace["response"] = response.text or ""
            parsed = response.parsed
            if not isinstance(parsed, self.response_model):  # type: ignore[arg-type]
                if response.text:
                    try:
                        parsed = self.response_model.model_validate_json(  # type: ignore[union-attr]
                            response.text
                        )
                    except Exception as exc:
                        raise RuntimeError(
                            f"Gemini returned a response that did not parse to "
                            f"{self.response_model.__name__}: {response.text!r}"  # type: ignore[union-attr]
                        ) from exc
                else:
                    raise RuntimeError(
                        f"Gemini returned an empty response (expected "
                        f"{self.response_model.__name__})"  # type: ignore[union-attr]
                    )
            return parsed


class GeminiPDFSkill(GeminiSkill):
    def run(self, pdf: bytes | GeminiFileRef, **prompt_kwargs: Any) -> BaseModel:
        prompt = self._prompt.format(**prompt_kwargs) if prompt_kwargs else self._prompt
        if isinstance(pdf, GeminiFileRef):
            part = types.Part.from_uri(file_uri=pdf.uri, mime_type=pdf.mime_type)
        else:
            part = types.Part.from_bytes(data=pdf, mime_type="application/pdf")
        return self._generate([part, prompt])


class GeminiTextSkill(GeminiSkill):
    def run(self, user_content: str, **prompt_kwargs: Any) -> BaseModel:
        system = self._prompt.format(**prompt_kwargs) if prompt_kwargs else self._prompt
        return self._generate([system, user_content])
