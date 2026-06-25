import pytest

from academicflow.ingestion.arxiv_client import build_query
from academicflow.ingestion.categories import (
    ALL_CATEGORIES,
    CATEGORY_LABELS,
    CURATED_CATEGORIES,
    PRESETS,
    InvalidCategoryError,
    normalize_categories,
    validate_category,
)


def test_validate_accepts_well_formed_categories() -> None:
    for c in (
        "cs.AI",
        "cs.CL",
        "stat.ML",
        "math.ST",
        "q-bio.QM",
        "physics.chem-ph",
        "cond-mat.mes-hall",
        "q-fin.MF",
        "hep-ex",
        "quant-ph",
    ):
        assert validate_category(c) == c


@pytest.mark.parametrize(
    "bad",
    [
        "foo",
        "cs",
        "cs.ai",
        "CS.AI",
        "",
        "cs.A1",
        ".AI",
        "physics.unknown-ph",
    ],
)
def test_validate_rejects_garbage(bad: str) -> None:
    with pytest.raises(InvalidCategoryError):
        validate_category(bad)


def test_full_taxonomy_is_self_consistent() -> None:
    assert ALL_CATEGORIES
    assert set(ALL_CATEGORIES) == set(CATEGORY_LABELS.keys())
    for c in ALL_CATEGORIES:
        assert validate_category(c) == c


def test_full_taxonomy_includes_cross_domain_samples() -> None:
    for c in (
        "physics.chem-ph",
        "q-bio.QM",
        "q-fin.MF",
        "astro-ph.CO",
        "math.AG",
        "cond-mat.supr-con",
        "hep-th",
        "quant-ph",
    ):
        assert c in ALL_CATEGORIES


def test_curated_categories_alias_still_works() -> None:
    assert CURATED_CATEGORIES == ALL_CATEGORIES


def test_presets_cover_broad_domains() -> None:
    for label in (
        "Physics (all)",
        "Mathematics (all)",
        "Biology (q-bio, all)",
        "Chemistry (physics.chem-ph)",
        "Astrophysics (all)",
    ):
        assert label in PRESETS
        assert PRESETS[label], f"{label} preset must not be empty"


def test_normalize_dedupes_and_preserves_order() -> None:
    assert normalize_categories(["cs.AI", "cs.CL", "cs.AI"]) == ["cs.AI", "cs.CL"]


def test_normalize_strips_and_skips_blanks() -> None:
    assert normalize_categories([" cs.AI ", "", "  ", "cs.CL"]) == ["cs.AI", "cs.CL"]


def test_normalize_none_returns_empty() -> None:
    assert normalize_categories(None) == []
    assert normalize_categories([]) == []


def test_build_query_keyword_only_default_or() -> None:
    assert (
        build_query(["text to sql", "benchmark"])
        == 'all:"text to sql" OR all:benchmark'
    )


def test_build_query_single_category() -> None:
    assert (
        build_query(["text to sql"], ["cs.AI"]) == '(cat:cs.AI) AND (all:"text to sql")'
    )


def test_build_query_multi_category_or_semantics() -> None:
    assert (
        build_query(["text to sql"], ["cs.AI", "cs.CL", "cs.DB"])
        == '(cat:cs.AI OR cat:cs.CL OR cat:cs.DB) AND (all:"text to sql")'
    )


def test_build_query_rejects_invalid_category() -> None:
    with pytest.raises(InvalidCategoryError):
        build_query(["x"], ["not-a-cat"])


def test_curated_and_presets_are_themselves_valid() -> None:
    for c in CURATED_CATEGORIES:
        validate_category(c)
    for cats in PRESETS.values():
        normalize_categories(cats)
