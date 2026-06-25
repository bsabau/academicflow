from __future__ import annotations

from academicflow.dashboard.queries import paper_ids_in_verified_themes
from academicflow.storage.models import PaperTheme


def _pt(paper_id: int, theme_id: int) -> PaperTheme:
    return PaperTheme(paper_id=paper_id, theme_id=theme_id, contribution="c")


def test_returns_papers_in_any_verified_theme() -> None:
    pts = [_pt(1, 10), _pt(2, 10), _pt(2, 20), _pt(3, 30)]
    out = paper_ids_in_verified_themes(pts, {10, 20})
    assert out == {1, 2}


def test_ignores_unverified_themes() -> None:
    pts = [_pt(1, 10), _pt(2, 99)]
    out = paper_ids_in_verified_themes(pts, {10})
    assert out == {1}


def test_empty_verified_set_yields_empty_result() -> None:
    pts = [_pt(1, 10), _pt(2, 20)]
    assert paper_ids_in_verified_themes(pts, set()) == set()


def test_empty_paper_themes_yields_empty_result() -> None:
    assert paper_ids_in_verified_themes([], {1, 2, 3}) == set()


def test_deduplicates_papers_across_themes() -> None:
    pts = [_pt(1, 10), _pt(1, 20)]
    out = paper_ids_in_verified_themes(pts, {10, 20})
    assert out == {1}
