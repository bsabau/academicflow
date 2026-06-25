from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic.config import Config as AlembicConfig
from dotenv import load_dotenv
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from academicflow.config import database_url, require_database_url
from academicflow.storage.models import Topic
from alembic import command

load_dotenv()

TEST_DB_NAME = "academicflow_test"
REPO_ROOT = Path(__file__).resolve().parents[1]


def _admin_url() -> str:
    return require_database_url().rsplit("/", 1)[0] + "/postgres"


def _test_db_url() -> str:
    return require_database_url().rsplit("/", 1)[0] + f"/{TEST_DB_NAME}"


def _upgrade_to_head(url: str) -> None:
    cfg = AlembicConfig(str(REPO_ROOT / "alembic.ini"))
    prev = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    try:
        command.upgrade(cfg, "head")
    finally:
        if prev is None:
            del os.environ["DATABASE_URL"]
        else:
            os.environ["DATABASE_URL"] = prev


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    if not database_url():
        pytest.skip("DATABASE_URL unset — skipping DB-backed tests")
    admin = create_engine(_admin_url(), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB_NAME}"))
        conn.execute(text(f"CREATE DATABASE {TEST_DB_NAME}"))
    admin.dispose()

    eng = create_engine(_test_db_url())
    with eng.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.commit()
    _upgrade_to_head(_test_db_url())

    yield eng

    eng.dispose()
    admin = create_engine(_admin_url(), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f"DROP DATABASE IF EXISTS {TEST_DB_NAME}"))
    admin.dispose()


@pytest.fixture
def db_session(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    transaction = connection.begin()
    SessionLocal = sessionmaker(bind=connection, expire_on_commit=False)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()


@pytest.fixture
def seeded_topic(db_session: Session) -> Topic:
    topic = Topic(name="LLM Evaluation", keywords=["llm", "evaluation", "benchmark"])
    db_session.add(topic)
    db_session.flush()
    return topic
