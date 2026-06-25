from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import MagicMock

import arxiv
import pytest

from academicflow.ingestion import arxiv_client as arxiv_client_module
from academicflow.ingestion.arxiv_client import ArxivClient, _extract_arxiv_id


def _result(
    entry_id: str, title: str = "T", authors: list[str] | None = None
) -> SimpleNamespace:
    return SimpleNamespace(
        entry_id=entry_id,
        title=title,
        summary="summary text",
        authors=[SimpleNamespace(name=n) for n in (authors or ["Alice"])],
        pdf_url=entry_id.replace("/abs/", "/pdf/") + ".pdf",
        published=datetime(2026, 1, 1, tzinfo=UTC),
    )


def test_extract_arxiv_id_strips_version() -> None:
    assert _extract_arxiv_id("http://arxiv.org/abs/2401.00001v3") == "2401.00001"


def test_extract_arxiv_id_no_version() -> None:
    assert _extract_arxiv_id("http://arxiv.org/abs/2401.00001") == "2401.00001"


def test_extract_arxiv_id_five_digit_suffix() -> None:
    assert _extract_arxiv_id("http://arxiv.org/abs/2401.12345v1") == "2401.12345"


def test_extract_arxiv_id_unparseable_raises() -> None:
    with pytest.raises(ValueError):
        _extract_arxiv_id("not-a-url")


def test_search_returns_pydantic_papers() -> None:
    mock = MagicMock()
    mock.results.return_value = iter(
        [
            _result("http://arxiv.org/abs/2401.00001v1", "Paper One", ["A", "B"]),
            _result("http://arxiv.org/abs/2401.00002v2", "Paper Two", ["C"]),
        ]
    )
    client = ArxivClient(client=mock)

    papers = client.search(keywords=["llm", "evaluation"], max_results=5)

    assert len(papers) == 2
    assert papers[0].arxiv_id == "2401.00001"
    assert papers[0].title == "Paper One"
    assert papers[0].authors == ["A", "B"]
    assert papers[1].arxiv_id == "2401.00002"
    mock.results.assert_called_once()


def test_search_passes_none_max_results_through_to_arxiv_search() -> None:
    import arxiv

    mock = MagicMock()
    mock.results.return_value = iter([])
    client = ArxivClient(client=mock)

    client.search(keywords=["llm"], max_results=None)

    search_obj = mock.results.call_args.args[0]
    assert isinstance(search_obj, arxiv.Search)
    assert search_obj.max_results is None


def test_search_retries_on_http_429(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(arxiv_client_module.time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr(arxiv_client_module.random, "uniform", lambda lo, hi: hi)

    mock = MagicMock()
    err = arxiv.HTTPError("http://export.arxiv.org/api/query", 1, 429)
    mock.results.side_effect = [
        err,
        err,
        iter([_result("http://arxiv.org/abs/2401.00001v1", "Paper One")]),
    ]
    warnings: list[str] = []
    client = ArxivClient(client=mock)

    papers = client.search(keywords=["llm"], max_results=5, log=warnings.append)

    assert [p.arxiv_id for p in papers] == ["2401.00001"]
    assert mock.results.call_count == 3
    assert sleeps == [10.0, 20.0]
    assert len(warnings) == 2
    assert "429" in warnings[0]


def test_search_jitter_stays_within_equal_jitter_bounds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(arxiv_client_module.time, "sleep", lambda s: sleeps.append(s))
    monkeypatch.setattr(arxiv_client_module.random, "uniform", lambda lo, hi: lo)

    mock = MagicMock()
    err = arxiv.HTTPError("http://export.arxiv.org/api/query", 1, 429)
    mock.results.side_effect = [
        err,
        err,
        iter([_result("http://arxiv.org/abs/2401.00001v1", "Paper One")]),
    ]
    ArxivClient(client=mock).search(keywords=["llm"], max_results=5)

    assert sleeps == [5.0, 10.0]


def test_search_does_not_retry_on_non_429(monkeypatch: pytest.MonkeyPatch) -> None:
    sleeps: list[float] = []
    monkeypatch.setattr(arxiv_client_module.time, "sleep", lambda s: sleeps.append(s))

    mock = MagicMock()
    mock.results.side_effect = arxiv.HTTPError(
        "http://export.arxiv.org/api/query", 1, 500
    )
    warnings: list[str] = []
    client = ArxivClient(client=mock)

    with pytest.raises(arxiv.HTTPError):
        client.search(keywords=["llm"], max_results=5, log=warnings.append)
    mock.results.assert_called_once()
    assert sleeps == []
    assert warnings == []
