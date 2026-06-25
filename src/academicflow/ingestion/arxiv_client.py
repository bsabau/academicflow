from __future__ import annotations

import logging
import os
import random
import re
import time
from collections.abc import Callable
from datetime import date

import arxiv

from academicflow.ingestion.categories import normalize_categories
from academicflow.models import ArxivPaper

_ARXIV_ID_RE = re.compile(r"(\d{4}\.\d{4,5})(?:v\d+)?$")

RETRY_MAX_ATTEMPTS = 5
RETRY_INITIAL_WAIT = 10.0
RETRY_MAX_WAIT = 120.0

DEFAULT_USER_AGENT = "bogdan-litreview/1.0 (mailto:hello@bogdansabau.eu)"

_log = logging.getLogger(__name__)
LogFn = Callable[[str], None]


def _is_rate_limit(exc: BaseException) -> bool:
    return isinstance(exc, arxiv.HTTPError) and getattr(exc, "status", None) == 429


def _extract_arxiv_id(entry_id: str) -> str:
    match = _ARXIV_ID_RE.search(entry_id)
    if match is None:
        raise ValueError(f"Could not parse arxiv id from {entry_id!r}")
    return match.group(1)


def _date_clause(start_date: date | None, end_date: date | None) -> str | None:
    if start_date is None and end_date is None:
        return None
    lo = start_date.strftime("%Y%m%d0000") if start_date else "000101010000"
    hi = end_date.strftime("%Y%m%d2359") if end_date else "999912312359"
    return f"submittedDate:[{lo} TO {hi}]"


_FIELD_PREFIXES: dict[str, str] = {"title": "ti", "abstract": "abs", "all": "all"}


def _format_keyword(keyword: str, prefix: str) -> str:
    if " " in keyword:
        return f'{prefix}:"{keyword}"'
    return f"{prefix}:{keyword}"


def build_query(
    keywords: list[str],
    categories: list[str] | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    operator: str = "or",
    field: str = "all",
) -> str:
    op = operator.lower()
    if op not in {"and", "or"}:
        raise ValueError(f"operator must be 'and' or 'or', got {operator!r}")
    prefix = _FIELD_PREFIXES.get(field)
    if prefix is None:
        raise ValueError(
            f"field must be one of {sorted(_FIELD_PREFIXES)}, got {field!r}"
        )
    joiner = " OR " if op == "or" else " AND "
    keyword_clause = joiner.join(_format_keyword(k, prefix) for k in keywords)
    parts: list[str] = []
    cats = normalize_categories(categories)
    if cats:
        parts.append("(" + " OR ".join(f"cat:{c}" for c in cats) + ")")
    if keyword_clause:
        parts.append(f"({keyword_clause})" if cats else keyword_clause)
    dc = _date_clause(start_date, end_date)
    if dc:
        parts.append(dc)
    return " AND ".join(parts)


class ArxivClient:
    def __init__(self, client: arxiv.Client | None = None) -> None:
        self._client = client or arxiv.Client()
        ua = os.environ.get("ARXIV_USER_AGENT") or DEFAULT_USER_AGENT
        session = getattr(self._client, "_session", None)
        if session is not None:
            session.headers["User-Agent"] = ua

    def search(
        self,
        keywords: list[str],
        max_results: int | None = None,
        categories: list[str] | None = None,
        start_date: date | None = None,
        end_date: date | None = None,
        operator: str = "or",
        field: str = "all",
        log: LogFn | None = None,
    ) -> list[ArxivPaper]:
        search = arxiv.Search(
            query=build_query(
                keywords,
                categories,
                start_date,
                end_date,
                operator=operator,
                field=field,
            ),
            max_results=max_results,
            sort_by=arxiv.SortCriterion.SubmittedDate,
            sort_order=arxiv.SortOrder.Descending,
        )
        results = self._results_with_retry(search, log=log or _log.warning)
        return [self._to_paper(r) for r in results]

    def _results_with_retry(
        self,
        search: arxiv.Search,
        *,
        log: LogFn,
    ) -> list[arxiv.Result]:
        wait = RETRY_INITIAL_WAIT
        for attempt in range(1, RETRY_MAX_ATTEMPTS):
            try:
                return list(self._client.results(search))
            except Exception as exc:  # noqa: BLE001 — re-raised below if not 429
                if not _is_rate_limit(exc):
                    raise
                sleep_for = wait / 2 + random.uniform(0, wait / 2)
                log(
                    f"ArXiv 429 (attempt {attempt}/{RETRY_MAX_ATTEMPTS}); "
                    f"sleeping {sleep_for:.1f}s before retry"
                )
                time.sleep(sleep_for)
                wait = min(wait * 2, RETRY_MAX_WAIT)
        return list(self._client.results(search))

    @staticmethod
    def _to_paper(result: arxiv.Result) -> ArxivPaper:
        return ArxivPaper(
            arxiv_id=_extract_arxiv_id(result.entry_id),
            title=result.title.strip(),
            authors=[a.name for a in result.authors],
            abstract=result.summary.strip(),
            pdf_url=result.pdf_url,
            published=result.published,
        )
