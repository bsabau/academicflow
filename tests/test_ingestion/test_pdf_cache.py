from pathlib import Path
from unittest.mock import patch

import pytest

from academicflow.ingestion.pdf_cache import CachedPdf, _path_for, fetch

_VALID_PDF = b"%PDF-1.4\n%minimal\n"


def test_path_for_safe_arxiv_id(tmp_path: Path) -> None:
    assert _path_for("2401.00001", tmp_path) == tmp_path / "2401.00001.pdf"


def test_path_for_old_style_id_is_sanitized(tmp_path: Path) -> None:
    assert _path_for("cs.AI/0012345", tmp_path) == tmp_path / "cs.AI_0012345.pdf"


@pytest.mark.parametrize("bad", ["../etc/passwd", "foo;rm", "a b"])
def test_path_for_rejects_unsafe_id(tmp_path: Path, bad: str) -> None:
    with pytest.raises(ValueError):
        _path_for(bad, tmp_path)


@patch("academicflow.ingestion.pdf_cache.download_pdf")
def test_cache_miss_downloads_and_writes(mock_download, tmp_path: Path) -> None:
    mock_download.return_value = _VALID_PDF

    result = fetch("2401.00001", "https://arxiv.org/pdf/2401.00001", tmp_path)

    assert isinstance(result, CachedPdf)
    assert result.cache_hit is False
    assert result.bytes_ == _VALID_PDF
    assert result.path == tmp_path / "2401.00001.pdf"
    assert result.path.read_bytes() == _VALID_PDF
    mock_download.assert_called_once()


@patch("academicflow.ingestion.pdf_cache.download_pdf")
def test_cache_hit_skips_download(mock_download, tmp_path: Path) -> None:
    (tmp_path / "2401.00001.pdf").write_bytes(_VALID_PDF)

    result = fetch("2401.00001", "https://arxiv.org/pdf/2401.00001", tmp_path)

    assert result.cache_hit is True
    assert result.bytes_ == _VALID_PDF
    mock_download.assert_not_called()


@patch("academicflow.ingestion.pdf_cache.download_pdf")
def test_zero_byte_file_treated_as_miss(mock_download, tmp_path: Path) -> None:
    (tmp_path / "2401.00001.pdf").write_bytes(b"")
    mock_download.return_value = _VALID_PDF

    result = fetch("2401.00001", "https://arxiv.org/pdf/2401.00001", tmp_path)

    assert result.cache_hit is False
    assert result.path.read_bytes() == _VALID_PDF


@patch("academicflow.ingestion.pdf_cache.download_pdf")
def test_corrupt_cache_entry_treated_as_miss(mock_download, tmp_path: Path) -> None:
    (tmp_path / "2401.00001.pdf").write_bytes(b"<html>503 from arxiv</html>")
    mock_download.return_value = _VALID_PDF

    result = fetch("2401.00001", "https://arxiv.org/pdf/2401.00001", tmp_path)

    assert result.cache_hit is False
    assert result.path.read_bytes() == _VALID_PDF
