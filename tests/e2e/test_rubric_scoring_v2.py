import pytest

from litgleaner.application.stages.archive import assessment_entries
from litgleaner.domain.citation import Citation
from litgleaner.domain.identity import Alias
from litgleaner.ports.store import TriageResult
from tests.e2e.conftest import Harness, paper

TOPIC = "alpha-topic"


def _id(harness: Harness, doi: str) -> str:
    (paper_id,) = harness.ctx.store.papers.find_ids_by_aliases((Alias("doi", doi),))
    return paper_id


@pytest.mark.parametrize("fulltext", [True, False])
def test_assess_persists_only_grounded_exclusions_and_score_uses_them(harness, fulltext):
    title = "Grounded Fulltext" if fulltext else "Grounded NoPDF"
    source = paper(title, doi="10.1000/grounded")
    quote = "We found it works." if fulltext else "Research on alpha and beta."
    rules = [
        {"key": key, "label": key, "condition": f"Evidence supports {key}", "requires_fulltext": ft}
        for key, ft in (
            ("grounded", False),
            ("made_up", False),
            ("needs_fulltext", True),
            ("null", False),
        )
    ]
    prompt = harness.ctx.llm.prompt_version("assess")
    harness.edit_rubric(lambda data: data.update(schema_version=2, exclusions=rules))
    ctx = harness.rebuild()
    harness.write_papers([source])
    harness.llm.overrides["assess"] = {
        "dimensions": {
            dim.key: {"level": 5, "reason": "Reason", "quote": None}
            for dim in ctx.rubrics["default"].dimensions
        },
        "goal_links": [],
        "exclusions": {
            "grounded": {"triggered": True, "quote": quote, "reason": "Evidence"},
            "made_up": {
                "triggered": True,
                "quote": "This is not in the source.",
                "reason": "Fabricated",
            },
            "needs_fulltext": {"triggered": True, "quote": quote, "reason": "Evidence"},
            "null": {"triggered": None, "quote": quote, "reason": "Not a decision"},
        },
    }
    assert harness.run().ok
    result = assessment_entries(ctx, _id(harness, "10.1000/grounded"))[TOPIC]
    assert ctx.llm.prompt_version("assess") == prompt
    assert result["fulltext_used"] is fulltext
    assert result["evidence"]["_exclusions"] == (
        ["grounded", "needs_fulltext"] if fulltext else ["grounded"]
    )
    assert result["tier"] == "drop" and result["score"] == 100
    request = next(call for call in harness.llm.calls if call.task == "assess")
    assert "Evidence supports grounded" in request.system


def _citation_metadata(harness: Harness) -> None:
    harness.write_papers(
        [
            paper("Cited", 5, doi="10.1000/cited", citation_count=2, published_at="2020-01-01"),
            paper("Citing", 5, doi="10.1000/citing"),
            paper("Out of scope", marker=" [[irrelevant]]", doi="10.1000/out"),
        ]
    )
    assert harness.run().ok
    ctx = harness.ctx
    target = _id(harness, "10.1000/cited")
    citing = _id(harness, "10.1000/citing")
    outside = _id(harness, "10.1000/out")
    ctx.store.judgments.save_triage(
        TriageResult(outside, TOPIC, "previous-profile", True, "Relevant", "v", "demo"),
        ctx.now_iso(),
    )
    for index, source in enumerate((citing, citing, outside)):
        ctx.store.citations.add(
            Citation(
                source,
                str(index),
                "Reference",
                "test",
                index,
                target,
                None,
                (),
                (),
                (),
                None,
                ctx.now_iso(),
            )
        )


def test_score_uses_distinct_current_topic_citations_and_assessment_date(harness):
    _citation_metadata(harness)

    def configure(data):
        data["schema_version"] = 2
        data["dimensions"][0]["weight"] -= 20
        data["bibliometrics"] = {
            "citation_impact": {
                "enabled": True,
                "weight": 20,
                "min_citations_after_years": [20, 10],
            }
        }

    harness.edit_rubric(configure)
    harness.rebuild()
    harness.clock.advance(days=20 * 365)
    assert harness.run(only="score").ok
    result = assessment_entries(harness.ctx, _id(harness, "10.1000/cited"))[TOPIC]
    assert result["score"] == 84 and result["tier"] == "must_read"
    assert harness.llm_calls("assess") == 2
