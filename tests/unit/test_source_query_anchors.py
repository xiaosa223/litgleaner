"""锚点查询的来源语法与逐词来源的本地过滤；不访问真实接口。"""

from datetime import date

import pytest
from tests.helpers.http import Router, fixture_json

from litgleaner.adapters.common.query import boolean_query, matches_terms
from litgleaner.adapters.common.window import Window
from litgleaner.adapters.sources.arxiv import _expression
from litgleaner.adapters.sources.core import search_query
from litgleaner.adapters.sources.crossref import CrossrefSource
from litgleaner.adapters.sources.europe_pmc import _query_text
from litgleaner.adapters.sources.openalex import OpenAlexSource
from litgleaner.adapters.sources.openreview import OpenReviewSource
from litgleaner.adapters.sources.pubmed import _term
from litgleaner.adapters.sources.semantic_scholar import SemanticScholarSource, bulk_query
from litgleaner.domain.query import HistoricalSearch, KeywordSearch, TermCount

GROUPS = (("RflyMAD", "RFly MAD"), ("diagnosis", "detection"))
TODAY = date(2026, 11, 5)


def anchored(**changes):
    return KeywordSearch(terms=(), required=GROUPS, exclude=("plant",), **changes)


def test_common_boolean_groups_and_parameterized_and_operator():
    query = anchored()
    assert boolean_query(query) == (
        '("RflyMAD" OR "RFly MAD") AND ("diagnosis" OR "detection") NOT ("plant")'
    )
    assert boolean_query(query, and_op="+", or_op="|", not_op="-") == (
        '("RflyMAD" | "RFly MAD") + ("diagnosis" | "detection") - ("plant")'
    )


@pytest.mark.parametrize(
    "title,abstract,expected",
    [
        ("RflyMAD diagnosis", None, True),
        ("RFly MAD", "detection", True),
        ("RflyMAD", None, False),
        ("diagnosis", None, False),
        ("RflyMAD diagnosis plant", None, False),
    ],
)
def test_common_matching_requires_every_group(title, abstract, expected):
    assert matches_terms(anchored(), title, abstract) is expected


def test_terms_and_required_groups_both_constrain_query():
    query = KeywordSearch(terms=("scope",), required=(("anchor",),))
    assert boolean_query(query) == '("scope") AND ("anchor")'
    assert matches_terms(query, "scope anchor", None)
    assert not matches_terms(query, "anchor", None)


def test_arxiv_required_syntax():
    assert _expression(anchored()) == (
        '(all:"RflyMAD" OR all:"RFly MAD") AND '
        '(all:"diagnosis" OR all:"detection") ANDNOT (all:"plant")'
    )


def test_pubmed_required_syntax():
    assert _term(anchored()) == (
        '("RflyMAD"[tiab] OR "RFly MAD"[tiab]) AND '
        '("diagnosis"[tiab] OR "detection"[tiab]) NOT ("plant"[tiab])'
    )


def test_europe_pmc_required_syntax():
    assert _query_text(anchored(), Window(TODAY, TODAY)) == (
        '("RflyMAD" OR "RFly MAD") AND ("diagnosis" OR "detection") NOT ("plant") '
        "AND FIRST_IDATE:[2026-11-05 TO 2026-11-05]"
    )


def test_core_required_uses_title_or_abstract_for_each_group():
    assert search_query(anchored(), Window(TODAY, TODAY)) == (
        '((title:"RflyMAD" OR abstract:"RflyMAD") OR '
        '(title:"RFly MAD" OR abstract:"RFly MAD")) AND '
        '((title:"diagnosis" OR abstract:"diagnosis") OR '
        '(title:"detection" OR abstract:"detection")) '
        "AND yearPublished>=2026 AND yearPublished<=2026"
    )


def test_semantic_scholar_required_uses_plus_for_conjunction():
    assert bulk_query(anchored()) == (
        '("RflyMAD" | "RFly MAD") + ("diagnosis" | "detection") -("plant")'
    )


@pytest.mark.parametrize("kind", ["daily", "history", "count"])
def test_openalex_preserves_required_in_all_search_paths(kind):
    router = Router().reply("/works", json_body={"results": [], "meta": {"count": 0}})
    source = OpenAlexSource(
        "source",
        {"min_interval_seconds": 0},
        contact_email=None,
        transport=router.transport,
        today=lambda: TODAY,
    )
    fields = {"terms": (), "required": GROUPS, "exclude": ("plant",)}
    if kind == "daily":
        query = KeywordSearch(**fields)
    elif kind == "history":
        query = HistoricalSearch(**fields, since=TODAY, until=TODAY, category="recent")
    else:
        query = TermCount(**fields, since=TODAY, until=TODAY)
    source.fetch(query, None)
    assert router.params()["search.title_abstract_keywords"] == boolean_query(anchored())


def test_semantic_history_preserves_required():
    router = Router().reply("/paper/search/bulk", json_body={"data": [], "total": 0})
    source = SemanticScholarSource(
        "source",
        {"min_interval_seconds": 0},
        contact_email=None,
        transport=router.transport,
        today=lambda: TODAY,
    )
    source.fetch(
        HistoricalSearch(
            terms=(),
            required=GROUPS,
            exclude=("plant",),
            since=TODAY,
            until=TODAY,
            category="recent",
        ),
        None,
    )
    assert router.params()["query"] == bulk_query(anchored())


def test_crossref_queries_all_groups_and_filters_all_groups():
    body = {
        "message": {
            "items": [
                {"title": ["RflyMAD diagnosis"], "DOI": "10.1000/yes"},
                {"title": ["RflyMAD"], "DOI": "10.1000/no"},
                {"title": ["RflyMAD diagnosis plant"], "DOI": "10.1000/excluded"},
            ]
        }
    }
    router = Router().reply("/works", json_body=body)
    source = CrossrefSource(
        "source",
        {"min_interval_seconds": 0},
        contact_email=None,
        transport=router.transport,
        today=lambda: TODAY,
    )
    result = source.fetch(anchored(), None)
    assert [router.params(i)["query.bibliographic"] for i in range(4)] == [
        *GROUPS[0],
        *GROUPS[1],
    ]
    assert len(router.requests) == 4
    assert [record.doi for record in result.records] == ["10.1000/yes"]


def test_openreview_queries_all_groups_and_filters_all_groups():
    body = fixture_json("openreview", "search.json")
    query = KeywordSearch(terms=(), required=(("diffusion", "editing"), ("caching",)))
    router = Router().reply("/notes/search", json_body=body)
    source = OpenReviewSource(
        "source",
        {"min_interval_seconds": 0},
        contact_email=None,
        transport=router.transport,
        today=lambda: date(2026, 10, 6),
    )
    result = source.fetch(query, None)
    assert [router.params(i)["term"] for i in range(3)] == ["diffusion", "editing", "caching"]
    assert len(router.requests) == 3
    assert len(result.records) == 1
    assert "Golden Path" in result.records[0].title
