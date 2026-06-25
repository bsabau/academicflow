from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

from dagster import ConfigurableResource, InitResourceContext
from pydantic import PrivateAttr
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session


class DbResource(ConfigurableResource):
    database_url: str
    _engine: Engine | None = PrivateAttr(default=None)

    @contextmanager
    def session(self) -> Iterator[Session]:
        if self._engine is None:
            self._engine = create_engine(self.database_url, pool_pre_ping=True)
        s = Session(self._engine)
        try:
            yield s
            s.commit()
        except Exception:
            s.rollback()
            raise
        finally:
            s.close()

    def teardown_after_execution(self, context: InitResourceContext) -> None:
        if self._engine is not None:
            self._engine.dispose()
            self._engine = None
