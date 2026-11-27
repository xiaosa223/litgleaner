from dataclasses import replace

import pytest

from litgleaner.application import learning, reader, review_session
from litgleaner.application.digest_review import build
from litgleaner.domain.errors import BudgetExceeded, TransientError
from litgleaner.domain.routing import Route
from tests.e2e.conftest import extraction_answer, paper
from tests.e2e.test_personal_knowledge_api import _CONCEPTS


def _route():
    return Route(id="weekly", topic="*", channel="me", schedule="weekly mon 09:00", kind="review")


def _facts(harness):
    harness.write_papers([paper("Recall paper", 5)])
    harness.llm.overrides["extract"] = {**extraction_answer(), "key_concepts": _CONCEPTS}
    assert harness.run().ok
    concept = harness.ctx.store.knowledge.resolve("problem")
    paper_id = harness.ctx.store.knowledge.occurrences(concept.id)[0].paper_id
    reader.set_reading_state(harness.ctx, paper_id, "read", None)
    learning.record_stance(harness.ctx, concept.id, "track")
    harness.clock.advance(days=1)
    return concept, paper_id


def test_review_contains_due_concept_latest_user_answer_and_source_paper(harness):
    concept, paper_id = _facts(harness)
    [item] = review_session.session(harness.ctx).items
    review_session.save_recall(harness.ctx, concept.id, item.review_key, "早先的回答")
    review_session.save_recall(harness.ctx, concept.id, item.review_key, "我最新的理解")
    review = build(harness.ctx, _route(), harness.ctx.topics["alpha-topic"], ())
    [recall] = review.recalls
    assert recall.concept_id == concept.id
    assert recall.name == "problem" and recall.question
    assert recall.answer == "我最新的理解"
    assert recall.paper_id == paper_id and recall.paper_title == "Recall paper"
    assert review.read_count == 1 and review.pushed_count == 1
    assert harness.llm_calls("review") == 0


def test_review_counts_only_weekly_sent_progress_not_pending_or_old_reads(harness):
    _, paper_id = _facts(harness)
    harness.clock.advance(days=8)
    review = build(harness.ctx, _route(), harness.ctx.topics["alpha-topic"], ())
    assert review.pushed_count == 0 and review.read_count == 0
    reader.set_reading_state(harness.ctx, paper_id, "read", None)
    review = build(harness.ctx, _route(), harness.ctx.topics["alpha-topic"], ())
    assert review.read_count == 1


@pytest.mark.parametrize("error", [BudgetExceeded("budget"), TransientError("offline")])
def test_review_model_failure_falls_back_to_facts_without_losing_recall(harness, error):
    _facts(harness)
    route = harness.ctx.llm.routes["triage"]
    harness.ctx = replace(
        harness.ctx,
        llm=replace(
            harness.ctx.llm,
            routes={
                **harness.ctx.llm.routes,
                "review": route,
            },
        ),
    )
    harness.llm.fail_tasks["review"] = [error]
    review = build(harness.ctx, _route(), harness.ctx.topics["alpha-topic"], ())
    assert review.statements == ()
    assert review.read_count == 1 and review.pushed_count == 1
    assert review.recalls[0].name == "problem"


def test_empty_review_avoids_model_even_when_task_configured(harness):
    route = harness.ctx.llm.routes["triage"]
    harness.ctx = replace(
        harness.ctx,
        llm=replace(
            harness.ctx.llm,
            routes={
                **harness.ctx.llm.routes,
                "review": route,
            },
        ),
    )
    review = build(harness.ctx, _route(), harness.ctx.topics["alpha-topic"], ())
    assert review.pushed_count == review.read_count == 0
    assert review.statements == review.recalls == ()
    assert harness.llm_calls("review") == 0
