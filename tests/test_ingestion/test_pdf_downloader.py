import httpx
import pytest

from academicflow.ingestion.pdf_downloader import PdfDownloadError, download_pdf


def test_download_returns_pdf_bytes(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(url: str, **kwargs: object) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"%PDF-1.4 fake content",
            headers={"content-type": "application/pdf"},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr("academicflow.ingestion.pdf_downloader.httpx.get", fake_get)

    data = download_pdf("https://arxiv.org/pdf/x.pdf")

    assert data.startswith(b"%PDF")


def test_download_raises_on_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(url: str, **kwargs: object) -> httpx.Response:
        return httpx.Response(
            404,
            content=b"not found",
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr("academicflow.ingestion.pdf_downloader.httpx.get", fake_get)

    with pytest.raises(PdfDownloadError):
        download_pdf("https://arxiv.org/pdf/missing.pdf")


def test_download_rejects_non_pdf_response(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_get(url: str, **kwargs: object) -> httpx.Response:
        return httpx.Response(
            200,
            content=b"<html>nope</html>",
            headers={"content-type": "text/html"},
            request=httpx.Request("GET", url),
        )

    monkeypatch.setattr("academicflow.ingestion.pdf_downloader.httpx.get", fake_get)

    with pytest.raises(PdfDownloadError, match="not a PDF"):
        download_pdf("https://arxiv.org/pdf/wrong.pdf")


def test_download_retries_transient_503_then_succeeds(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    responses = iter(
        [
            httpx.Response(
                503, content=b"unavailable", request=httpx.Request("GET", "u")
            ),
            httpx.Response(
                200,
                content=b"%PDF-1.4 ok",
                headers={"content-type": "application/pdf"},
                request=httpx.Request("GET", "u"),
            ),
        ]
    )
    calls: list[str] = []

    def fake_get(url: str, **kwargs: object) -> httpx.Response:
        calls.append(url)
        return next(responses)

    monkeypatch.setattr("academicflow.ingestion.pdf_downloader.httpx.get", fake_get)
    monkeypatch.setattr(
        "academicflow.ingestion.pdf_downloader.time.sleep", lambda _s: None
    )

    data = download_pdf("https://arxiv.org/pdf/x.pdf")

    assert data.startswith(b"%PDF")
    assert len(calls) == 2


def test_download_does_not_retry_permanent_404(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[str] = []

    def fake_get(url: str, **kwargs: object) -> httpx.Response:
        calls.append(url)
        return httpx.Response(404, content=b"gone", request=httpx.Request("GET", url))

    monkeypatch.setattr("academicflow.ingestion.pdf_downloader.httpx.get", fake_get)
    monkeypatch.setattr(
        "academicflow.ingestion.pdf_downloader.time.sleep", lambda _s: None
    )

    with pytest.raises(PdfDownloadError):
        download_pdf("https://arxiv.org/pdf/missing.pdf")

    assert len(calls) == 1
