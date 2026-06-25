from datetime import date

import pytest

from academicflow.ingestion.arxiv_client import build_query


def test_keyword_only_phrase_quoted_default_or() -> None:
    assert build_query(["text to sql"]) == 'all:"text to sql"'


def test_start_date_emits_submitted_date_clause() -> None:
    q = build_query(["text to sql"], start_date=date(2026, 1, 1))
    assert q == 'all:"text to sql" AND submittedDate:[202601010000 TO 999912312359]'


def test_end_date_only_emits_open_lower_bound() -> None:
    q = build_query(["x"], end_date=date(2024, 12, 31))
    assert q == "all:x AND submittedDate:[000101010000 TO 202412312359]"


def test_full_range_with_categories_matches_live_arxiv_shape() -> None:
    q = build_query(
        ["text to sql"],
        categories=["cs.AI", "cs.CL", "cs.DB"],
        start_date=date(2026, 1, 1),
        end_date=date(2026, 12, 31),
    )
    assert q == (
        '(cat:cs.AI OR cat:cs.CL OR cat:cs.DB) AND (all:"text to sql") '
        "AND submittedDate:[202601010000 TO 202612312359]"
    )


def test_multiple_keywords_default_or() -> None:
    q = build_query(["ai", "assisted programming", "software engineering"])
    assert q == 'all:ai OR all:"assisted programming" OR all:"software engineering"'


def test_multiple_keywords_explicit_and_phrase_quotes_multi_word() -> None:
    q = build_query(
        ["ai", "assisted programming", "software engineering"], operator="and"
    )
    assert q == ('all:ai AND all:"assisted programming" AND all:"software engineering"')


def test_or_with_categories_keeps_paren_wrap() -> None:
    q = build_query(
        ["ai", "developer productivity"],
        categories=["cs.SE", "cs.AI"],
        operator="or",
    )
    assert q == (
        '(cat:cs.SE OR cat:cs.AI) AND (all:ai OR all:"developer productivity")'
    )


def test_and_with_categories_keeps_paren_wrap_and_phrase_quotes() -> None:
    q = build_query(
        ["ai", "developer productivity"],
        categories=["cs.SE", "cs.AI"],
        operator="and",
    )
    assert q == (
        '(cat:cs.SE OR cat:cs.AI) AND (all:ai AND all:"developer productivity")'
    )


def test_or_phrase_quotes_multi_word_keywords() -> None:
    q = build_query(
        ["data centers", "artificial intelligence", "energy consumption"],
        operator="or",
    )
    assert q == (
        'all:"data centers" OR all:"artificial intelligence" '
        'OR all:"energy consumption"'
    )


def test_and_phrase_quotes_only_multi_word_keywords() -> None:
    q = build_query(
        ["data centers", "artificial intelligence", "energy consumption"],
        operator="and",
    )
    assert q == (
        'all:"data centers" AND all:"artificial intelligence" '
        'AND all:"energy consumption"'
    )


def test_invalid_operator_raises() -> None:
    with pytest.raises(ValueError, match="operator must be"):
        build_query(["x"], operator="xor")


def test_field_title_uses_ti_prefix() -> None:
    q = build_query(["text to sql", "nl2sql"], field="title")
    assert q == 'ti:"text to sql" OR ti:nl2sql'


def test_field_abstract_uses_abs_prefix() -> None:
    q = build_query(["text to sql"], field="abstract")
    assert q == 'abs:"text to sql"'


def test_field_default_is_all() -> None:
    assert build_query(["nl2sql"]) == "all:nl2sql"
    assert build_query(["nl2sql"], field="all") == "all:nl2sql"


def test_field_with_categories_and_operator() -> None:
    q = build_query(
        ["text to sql", "schema linking"],
        categories=["cs.DB"],
        operator="and",
        field="title",
    )
    assert q == '(cat:cs.DB) AND (ti:"text to sql" AND ti:"schema linking")'


def test_invalid_field_raises() -> None:
    with pytest.raises(ValueError, match="field must be"):
        build_query(["x"], field="fulltext")


@pytest.mark.parametrize(
    "start,end,expected_lo,expected_hi",
    [
        (date(2024, 6, 15), None, "202406150000", "999912312359"),
        (None, date(2024, 6, 15), "000101010000", "202406152359"),
        (date(2024, 1, 1), date(2024, 1, 31), "202401010000", "202401312359"),
    ],
)
def test_date_clause_bounds(start, end, expected_lo, expected_hi) -> None:
    q = build_query(["k"], start_date=start, end_date=end)
    assert f"submittedDate:[{expected_lo} TO {expected_hi}]" in q
