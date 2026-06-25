from __future__ import annotations

from enum import StrEnum


class PipelineStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    SUCCESS = "success"
    PARTIAL = "partial"
    FAILED = "failed"
    CANCELED = "canceled"


class PipelineSource(StrEnum):
    SCHEDULED = "scheduled"
    BACKFILL = "backfill"
    MANUAL = "manual"
    TOPIC_CREATED = "topic_created"


class SearchField(StrEnum):
    TITLE = "title"
    ABSTRACT = "abstract"
    ALL = "all"
