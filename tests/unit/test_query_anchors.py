"""锚点定义、旧查询指纹和本地命中证据。"""

from datetime import date

import pytest
from pydantic import ValidationError

from litgleaner.domain.keyword_filter import filter_keywords, scope_term_count
from litgleaner.domain.query import (
    CitationWatch,
    HistoricalSearch,
    KeywordSearch,
    TermCount,
    plan_queries,
)
from litgleaner.domain.topic import Topic, TopicGoal, TopicQuery, TopicSeeds


def topic(**changes):
    return Topic(
        id="test",
        name="test",
        background="Background",
        content="Content",
        goals=(TopicGoal(id="g1", text="Goal"),),
        rubric="default",
        **changes,
    )


def test_old_topic_hash_is_fixed_and_only_nonempty_anchors_change_it():
    assert topic().topic_hash == "b3ccd713e162fd23"
    assert topic(seeds=TopicSeeds(dois=("10.1234/ordinary",))).topic_hash == topic().topic_hash
    assert topic(seeds=TopicSeeds(anchor_dois=("10.1234/anchor",))).topic_hash != topic().topic_hash
    query = TopicQuery(include=("alpha",), anchors=("alpha",))
    assert topic(query=query).topic_hash != topic(query=TopicQuery(include=("alpha",))).topic_hash


def test_anchors_are_include_subset_and_groups_deduplicate_in_order():
    with pytest.raises(ValidationError, match="include"):
        TopicQuery(include=("alpha",), anchors=("missing",))
    query = TopicQuery(
        include=("alpha", "beta"),
        anchors=("beta", "alpha", "beta"),
        synonyms={"alpha": ("a", "alpha", "a"), "beta": ("b",)},
    )
    assert query.required == (("beta", "b"), ("alpha", "a"))
    assert query.terms == ("alpha", "beta", "a", "b")


def test_old_query_hashes_are_fixed():
    fields = {
        "terms": ("x",),
        "exclude": ("y",),
        "since": date(2000, 1, 1),
        "until": date(2025, 1, 1),
    }
    assert KeywordSearch(terms=("x",), exclude=("y",)).hash == "abce1dd3af5e1982"
    assert HistoricalSearch(**fields, category="recent").hash == "f664d0d7fbb5945f"
    assert TermCount(**fields).hash == "b87af3e828b98863"


@pytest.mark.parametrize("kind", [KeywordSearch, HistoricalSearch, TermCount])
def test_required_permits_empty_terms_but_neither_can_be_empty(kind):
    fields = {} if kind is KeywordSearch else {"since": date(2000, 1, 1), "until": date(2025, 1, 1)}
    if kind is HistoricalSearch:
        fields["category"] = "recent"
    query = kind(terms=(), required=(("alpha", "a"), ("beta",)), **fields)
    assert query.required == (("alpha", "a"), ("beta",))
    with pytest.raises(ValidationError):
        kind(terms=(), **fields)
    with pytest.raises(ValidationError):
        kind(terms=(), required=((),), **fields)


def test_daily_queries_only_search_anchor_groups_and_watch_all_seed_dois():
    value = topic(
        query=TopicQuery(include=("alpha", "scope"), anchors=("alpha",)),
        seeds=TopicSeeds(dois=("10.1234/seed",), anchor_dois=("10.1234/anchor",)),
    )
    queries = plan_queries((value,), {})
    keyword = next(item for item in queries if isinstance(item, KeywordSearch))
    assert keyword.terms == () and keyword.required == (("alpha",),)
    assert next(item for item in queries if isinstance(item, CitationWatch)).dois == (
        "10.1234/seed",
        "10.1234/anchor",
    )


def test_anchor_matching_reports_canonical_terms_and_missing_group():
    query = TopicQuery(
        include=("alpha", "beta", "scope"),
        anchors=("alpha", "beta"),
        synonyms={"alpha": ("first",), "beta": ("second",)},
    )
    passed = filter_keywords("first and second", None, query)
    assert passed.passed and passed.match.kind == "anchor"
    assert passed.match.terms == ("alpha", "beta")
    rejected = filter_keywords("first scope", None, query)
    assert not rejected.passed and "beta" in rejected.reason and rejected.match is None


def test_citation_bypasses_include_but_never_exclusion_and_term_is_canonical():
    query = TopicQuery(include=("alpha",), anchors=("alpha",), exclude=("survey",))
    passed = filter_keywords("unrelated", None, query, cites_anchor=True)
    assert passed.passed and passed.match.kind == "cites_anchor" and passed.match.terms == ()
    assert not filter_keywords("survey", None, query, cites_anchor=True).passed
    query = TopicQuery(include=("alpha",), synonyms={"alpha": ("first",)})
    result = filter_keywords("first", None, query)
    assert result.match.kind == "term" and result.match.terms == ("alpha",)


def test_scope_counts_canonical_nonanchor_concepts_once():
    query = TopicQuery(
        include=("alpha", "beta", "gamma"),
        anchors=("alpha",),
        synonyms={"beta": ("second",), "gamma": ("third",)},
    )
    assert scope_term_count("alpha beta second", "third", query) == 2
    assert scope_term_count("alpha", None, query) == 0
