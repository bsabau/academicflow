from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

from academicflow.ingestion.pdf_downloader import download_pdf

DEFAULT_STORAGE_DIR = "./pdf_storage"

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9._\-/]+$")


@dataclass(frozen=True)
class CachedPdf:
    bytes_: bytes
    path: Path
    cache_hit: bool


def _storage_dir() -> Path:
    return Path(os.environ.get("PDF_STORAGE_DIR", DEFAULT_STORAGE_DIR))


def _path_for(arxiv_id: str, storage_dir: Path | None = None) -> Path:
    if not _SAFE_ID_RE.match(arxiv_id) or ".." in arxiv_id or arxiv_id.startswith("/"):
        raise ValueError(f"Refusing to cache PDF for unsafe arxiv_id {arxiv_id!r}")
    safe = arxiv_id.replace("/", "_")
    return (storage_dir or _storage_dir()) / f"{safe}.pdf"


def fetch(arxiv_id: str, pdf_url: str, storage_dir: Path | None = None) -> CachedPdf:
    target = _path_for(arxiv_id, storage_dir)
    if target.exists() and target.stat().st_size > 0:
        data = target.read_bytes()
        if data.startswith(b"%PDF"):
            return CachedPdf(bytes_=data, path=target, cache_hit=True)

    pdf_bytes = download_pdf(pdf_url)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".part")
    tmp.write_bytes(pdf_bytes)
    tmp.replace(target)
    return CachedPdf(bytes_=pdf_bytes, path=target, cache_hit=False)
