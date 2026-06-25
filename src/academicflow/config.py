from __future__ import annotations

import os


def database_url() -> str | None:
    return os.environ.get("DATABASE_URL")


def require_database_url() -> str:
    url = database_url()
    if not url:
        raise RuntimeError(
            "DATABASE_URL is not set. Configure it in `.env` / docker compose."
        )
    return url
