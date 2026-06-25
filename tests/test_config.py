from __future__ import annotations

import pytest

from academicflow.config import database_url, require_database_url


def test_database_url_returns_env_value(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://stub/abc")
    assert database_url() == "postgresql://stub/abc"


def test_database_url_none_when_unset(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    assert database_url() is None


def test_require_database_url_returns_env_value(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://stub/xyz")
    assert require_database_url() == "postgresql://stub/xyz"


def test_require_database_url_raises_when_unset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with pytest.raises(RuntimeError, match="DATABASE_URL is not set"):
        require_database_url()


def test_resolution_is_per_call(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DATABASE_URL", "postgresql://first")
    assert database_url() == "postgresql://first"
    monkeypatch.setenv("DATABASE_URL", "postgresql://second")
    assert database_url() == "postgresql://second"
