from __future__ import annotations

from sqlalchemy import func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from academicflow.storage.models import Setting

GEMINI_MODEL_KEY = "gemini_model"
GEMINI_TEMPERATURE_KEY = "gemini_temperature"
CONTRADICTION_SIMILARITY_THRESHOLD_KEY = "contradiction_similarity_threshold"


class SettingsRepository:
    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, key: str, default: str | None = None) -> str | None:
        row = self._session.get(Setting, key)
        return row.value if row is not None else default

    def set(self, key: str, value: str) -> Setting:
        stmt = (
            insert(Setting)
            .values(key=key, value=value)
            .on_conflict_do_update(
                index_elements=[Setting.key],
                set_={"value": value, "updated_at": func.now()},
            )
            .returning(Setting)
        )
        row = self._session.scalars(stmt).one()
        self._session.flush()
        return row
