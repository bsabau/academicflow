from datetime import UTC, datetime

from sqlalchemy.orm import Session

from academicflow.storage.models import Setting
from academicflow.storage.repositories import GEMINI_MODEL_KEY, SettingsRepository


def test_get_missing_returns_default(db_session: Session) -> None:
    repo = SettingsRepository(db_session)

    assert repo.get(GEMINI_MODEL_KEY) is None
    assert repo.get(GEMINI_MODEL_KEY, default="gemini-3.1-flash-lite") == (
        "gemini-3.1-flash-lite"
    )


def test_set_then_get_returns_value(db_session: Session) -> None:
    repo = SettingsRepository(db_session)

    repo.set(GEMINI_MODEL_KEY, "gemini-3-flash")

    assert repo.get(GEMINI_MODEL_KEY) == "gemini-3-flash"


def test_set_upserts_existing_key(db_session: Session) -> None:
    repo = SettingsRepository(db_session)

    repo.set(GEMINI_MODEL_KEY, "gemini-3-flash")
    repo.set(GEMINI_MODEL_KEY, "gemini-3.1-pro-preview")

    assert repo.get(GEMINI_MODEL_KEY) == "gemini-3.1-pro-preview"


def test_set_bumps_updated_at_on_conflict(db_session: Session) -> None:
    stale = datetime(2020, 1, 1, tzinfo=UTC)
    db_session.add(Setting(key=GEMINI_MODEL_KEY, value="old", updated_at=stale))
    db_session.flush()

    row = SettingsRepository(db_session).set(GEMINI_MODEL_KEY, "new")

    assert row.updated_at > stale
