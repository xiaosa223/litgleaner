"""锚点检索与候选过滤顺序。"""

from tests.unit.test_survey_sources import FakeSource, context, record, result, topic

from litgleaner.application.survey_sources import collect
from litgleaner.domain.citation import ReferenceRecord
from litgleaner.domain.identity import Alias
from litgleaner.domain.query import HistoricalCitations, HistoricalSearch, ReferenceList
from litgleaner.domain.survey import SurveySettings
from litgleaner.domain.survey_candidates import CandidatePool, select_candidates
from litgleaner.domain.topic import TopicQuery


def test_filtering_precedes_cap_and_scope_concepts_rank_before_reference_count():
    records = [
        record("ocean graph", "10.1000/excluded"),
        record("graph", "10.1000/b"),
        record("graph network diagnosis", "10.1000/a"),
        record("unrelated", "10.1000/irrelevant"),
    ]
    source = FakeSource(lambda q: result(records), (HistoricalSearch,))
    found = collect(
        context(source=source),
        topic(
            query={
                "include": ["graph", "diagnosis"],
                "synonyms": {"graph": ["network"]},
                "exclude": ["ocean"],
            }
        ),
        SurveySettings(candidate_limit=1),
        dois=(),
    )
    assert [c.record.doi for c in found.candidates] == ["10.1000/a"]
    assert found.locally_rejected == 2
    assert found.candidates[0].match.kind == "term"
    assert found.candidates[0].match.terms == ("graph",)


def test_anchor_citations_use_candidate_limit_and_bypass_missing_words_with_real_edges():
    source = FakeSource(
        lambda q: result(
            [
                record("unrelated title", "10.1000/citing"),
                record("ocean graph", "10.1000/excluded"),
                record("third work", "10.1000/third"),
            ]
        )
    )
    found = collect(
        context(source=source),
        topic(seeds={"anchor_dois": ["10.1000/anchor"]}),
        SurveySettings(candidate_limit=3, expansion_limit=1),
        dois=(),
    )
    citations = [q for q in source.calls if isinstance(q, HistoricalCitations)]
    assert len(citations) == 1 and citations[0].limit == 3
    assert not any(isinstance(q, ReferenceList) for q in source.calls)
    assert {c.record.doi for c in found.candidates} == {"10.1000/citing", "10.1000/third"}
    assert all(c.match.kind == "cites_anchor" for c in found.candidates)
    assert found.locally_rejected == 1
    assert len(found.edges) == 3


def test_anchor_history_requires_groups_and_later_round_does_not_repeat_anchor_expansion():
    source = FakeSource(lambda q: result())
    anchored = topic(
        query={
            "include": ["graph", "diagnosis"],
            "anchors": ["graph"],
            "synonyms": {"graph": ["network"]},
        },
        seeds={"anchor_dois": ["10.1000/anchor"]},
    )
    collect(context(source=source), anchored, SurveySettings(), dois=())
    history = [q for q in source.calls if isinstance(q, HistoricalSearch)]
    assert len(history) == 3
    assert all(q.terms == () and q.required == (("graph", "network"),) for q in history)
    source.calls.clear()
    collect(
        context(source=source),
        anchored,
        SurveySettings(),
        dois=("10.1000/highscore",),
        historical=False,
    )
    assert all(q.dois == ("10.1000/highscore",) for q in source.calls)


def test_scope_ranking_counts_concepts_once_and_excludes_anchor_concepts():

    pool = CandidatePool()
    pool.add(record("dataset graph network", "10.1000/many"), "s", "references", ("a", "b"))
    pool.add(record("dataset graph diagnosis", "10.1000/scope"), "s", "reviews")
    pool.add(record("dataset graph", "10.1000/tie-b"), "s", "reviews")
    pool.add(record("dataset network", "10.1000/tie-a"), "s", "reviews")
    selected, rejected = select_candidates(
        pool.candidates(),
        (),
        TopicQuery(
            include=("dataset", "graph", "diagnosis"),
            anchors=("dataset",),
            synonyms={"graph": ("network",)},
        ),
        (),
    )
    assert rejected == 0
    assert [item.record.doi for item in selected] == [
        "10.1000/scope",
        "10.1000/many",
        "10.1000/tie-a",
        "10.1000/tie-b",
    ]
    assert all(item.match.kind == "anchor" for item in selected)


def test_seed_and_anchor_limits_are_independent_and_reference_direction_is_not_anchor_hit():

    def fetch(query):
        if isinstance(query, ReferenceList):
            target = record("Unrelated target", "10.1000/target")
            return result(
                [target],
                [
                    ReferenceRecord(
                        query.dois[0],
                        0,
                        "Raw text",
                        target.title,
                        (Alias("doi", target.doi),),
                    )
                ],
            )
        return result([record("Graph citing", "10.1000/citing")])

    source = FakeSource(fetch, (ReferenceList, HistoricalCitations))
    found = collect(
        context(source=source),
        topic(seeds={"anchor_dois": ["10.1000/anchor-a", "10.1000/anchor-b"]}),
        SurveySettings(seed_limit=1),
        dois=("10.1000/ordinary",),
    )
    assert len(source.calls) == 3
    assert {q.dois for q in source.calls} == {("10.1000/anchor-a",), ("10.1000/ordinary",)}
    assert len(found.candidates) == 1 and found.locally_rejected == 1
    assert found.candidates[0].match.kind == "cites_anchor"
    assert any("seed_limit" in gap for gap in found.uncovered)


def test_anchor_also_listed_as_ordinary_seed_is_only_fetched_once_as_anchor():
    source = FakeSource(lambda q: result(), (HistoricalCitations, ReferenceList))
    collect(
        context(source=source),
        topic(
            seeds={
                "dois": ["10.1000/anchor"],
                "anchor_dois": ["DOI:10.1000/anchor"],
            }
        ),
        SurveySettings(candidate_limit=100, expansion_limit=20),
        dois=("10.1000/anchor",),
    )
    assert len(source.calls) == 1
    assert isinstance(source.calls[0], HistoricalCitations)
    assert source.calls[0].limit == 100
