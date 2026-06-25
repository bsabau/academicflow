from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from academicflow.processing.skills.gemini_files import (
    EXPIRY_THRESHOLD,
    GeminiFileRef,
    is_expired,
    upload_pdf,
)


def _fake_file(state: str = "ACTIVE") -> MagicMock:
    f = MagicMock()
    f.uri = "https://generativelanguage.googleapis.com/v1beta/files/abc123"
    f.name = "files/abc123"
    f.state = MagicMock(name=state)
    f.state.name = state
    return f


def test_is_expired_uses_47h_threshold() -> None:
    now = datetime(2026, 5, 14, 12, 0, tzinfo=UTC)
    assert not is_expired(now - timedelta(hours=46), now=now)
    assert is_expired(now - EXPIRY_THRESHOLD, now=now)
    assert is_expired(now - timedelta(hours=48), now=now)


def test_is_expired_normalizes_naive_datetime() -> None:
    now = datetime(2026, 5, 14, 12, 0, tzinfo=UTC)
    naive = (now - timedelta(hours=46)).replace(tzinfo=None)
    assert not is_expired(naive, now=now)


def test_upload_pdf_returns_ref_for_active_file() -> None:
    client = MagicMock()
    client.files.upload.return_value = _fake_file("ACTIVE")

    ref = upload_pdf(client, b"%PDF-1.4\n", display_name="2401.00001")

    assert isinstance(ref, GeminiFileRef)
    assert ref.uri.endswith("/abc123")
    assert ref.mime_type == "application/pdf"
    upload_kwargs = client.files.upload.call_args.kwargs
    assert upload_kwargs["config"].mime_type == "application/pdf"
    assert upload_kwargs["config"].display_name == "2401.00001"


def test_upload_pdf_polls_until_active() -> None:
    client = MagicMock()
    client.files.upload.return_value = _fake_file("PROCESSING")
    client.files.get.side_effect = [_fake_file("PROCESSING"), _fake_file("ACTIVE")]

    ref = upload_pdf(client, b"%PDF")

    assert ref.uri.endswith("/abc123")
    assert client.files.get.call_count == 2


def test_upload_pdf_raises_if_never_active(monkeypatch: pytest.MonkeyPatch) -> None:
    client = MagicMock()
    client.files.upload.return_value = _fake_file("PROCESSING")
    client.files.get.return_value = _fake_file("PROCESSING")
    monkeypatch.setattr(
        "academicflow.processing.skills.gemini_files._ACTIVE_POLL_SECONDS", 0.0
    )
    monkeypatch.setattr(
        "academicflow.processing.skills.gemini_files._ACTIVE_POLL_MAX", 3
    )

    with pytest.raises(RuntimeError, match="did not become ACTIVE"):
        upload_pdf(client, b"%PDF")
