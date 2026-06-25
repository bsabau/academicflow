from __future__ import annotations

import io
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from google import genai
from google.genai import types

EXPIRY_THRESHOLD = timedelta(hours=47)

_ACTIVE_POLL_SECONDS = 0.5
_ACTIVE_POLL_MAX = 30


@dataclass(frozen=True)
class GeminiFileRef:
    uri: str
    name: str
    mime_type: str
    uploaded_at: datetime


def is_expired(uploaded_at: datetime, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    if uploaded_at.tzinfo is None:
        uploaded_at = uploaded_at.replace(tzinfo=UTC)
    return (now - uploaded_at) >= EXPIRY_THRESHOLD


def upload_pdf(
    client: genai.Client,
    pdf_bytes: bytes,
    *,
    display_name: str | None = None,
) -> GeminiFileRef:
    config = types.UploadFileConfig(
        mime_type="application/pdf", display_name=display_name
    )
    uploaded = client.files.upload(file=io.BytesIO(pdf_bytes), config=config)
    name = uploaded.name
    if name is None:
        raise RuntimeError("Gemini upload returned a file with no name")
    state = getattr(uploaded.state, "name", str(uploaded.state))

    polled = 0
    while state == "PROCESSING" and polled < _ACTIVE_POLL_MAX:
        time.sleep(_ACTIVE_POLL_SECONDS)
        polled += 1
        uploaded = client.files.get(name=name)
        state = getattr(uploaded.state, "name", str(uploaded.state))

    if state != "ACTIVE":
        raise RuntimeError(
            f"Gemini file {name} did not become ACTIVE (state={state!r}) "
            f"after {polled * _ACTIVE_POLL_SECONDS:.1f}s"
        )

    if uploaded.uri is None:
        raise RuntimeError(f"Gemini file {name} became ACTIVE without a uri")
    return GeminiFileRef(
        uri=uploaded.uri,
        name=name,
        mime_type="application/pdf",
        uploaded_at=datetime.now(UTC),
    )
