import json

from litgleaner.application import qa, qa_threads, qa_views
from litgleaner.application.pipeline import run_on_demand
from litgleaner.application.qa_live import LiveSubscription
from litgleaner.ports.llm import StructuredDone, TextDelta
from tests.e2e.relate_helpers import HERE
from tests.e2e.test_qa_history_context import history_case

__all__ = ["history_case"]


def _capture(ctx, monkeypatch, question_id) -> list[LiveSubscription]:
    subscriptions = []
    original = ctx.qa_live.start

    def start(id_, **kwargs):
        original(id_, **kwargs)
        subscriptions.append(ctx.qa_live.subscribe(question_id))

    monkeypatch.setattr(ctx.qa_live, "start", start)
    return subscriptions


def _drain(subscription):
    events = []
    while not subscription.closed:
        if event := subscription.get(timeout=0):
            events.append(event)
    return events


def test_ask_stage_streams_draft_then_persists_verified_view(harness, history_case, monkeypatch):
    thread = qa_threads.create(harness.ctx, "paper", history_case)
    harness.llm.overrides["ask"] = {
        "statements": [
            {
                "text": "Verified result",
                "citations": [{"paper_id": history_case, "page": 2, "quote": HERE}],
            }
        ]
    }
    question = qa.queue(harness.ctx, thread.id, "Explain the comparison", request_id="stream")
    subscriptions = _capture(harness.ctx, monkeypatch, question.id)
    assert run_on_demand(harness.ctx).ok
    events = _drain(subscriptions[0])
    assert [event.data for event in events if event.kind == "phase"] == [
        "retrieving",
        "sending",
        "generating",
        "verifying",
    ]
    assert [event.data for event in events if event.kind == "draft"][-1] == "Verified result"
    assert events[-1].kind == "final" and events[-1].data == question.id
    view = qa_views.view(harness.ctx, question)
    assert view.answer.statements[0].citations[0].quote == HERE
    assert not view.answer.statements[0].inference
    assert harness.ctx.qa_live.subscribe(question.id).get().kind == "not_live"


def test_invalid_draft_is_replaced_by_verified_answer(harness, history_case, monkeypatch):
    thread = qa_threads.create(harness.ctx, "paper", history_case)
    harness.llm.overrides["ask"] = {
        "statements": [
            {
                "text": "Discard this draft",
                "citations": [{"paper_id": "absent", "page": 2, "quote": HERE}],
            }
        ]
    }
    question = qa.queue(harness.ctx, thread.id, "Explain the comparison", request_id="discard")
    subscriptions = _capture(harness.ctx, monkeypatch, question.id)
    assert run_on_demand(harness.ctx).ok
    events = _drain(subscriptions[0])
    assert any(event.kind == "draft" and event.data == "Discard this draft" for event in events)
    answer = qa.answer(harness.ctx, question.id)
    assert answer is not None
    assert all(statement.text != "Discard this draft" for statement in answer.statements)
    assert events[-1].kind == "final"


def test_draft_precedes_provider_completion_and_is_not_persisted(
    harness, history_case, monkeypatch
):
    thread = qa_threads.create(harness.ctx, "paper", history_case)
    question = qa.queue(harness.ctx, thread.id, "Explain the comparison", request_id="partial")
    subscriptions = _capture(harness.ctx, monkeypatch, question.id)
    observed = []

    def stream(request):
        response = harness.llm.complete(request)
        text = json.dumps(dict(response.data))
        yield TextDelta(text)
        observed.extend(_drain_available(subscriptions[0]))
        assert qa.answer(harness.ctx, question.id) is None
        yield StructuredDone(response)

    monkeypatch.setattr(harness.llm, "complete_stream", stream)
    assert run_on_demand(harness.ctx).ok
    assert any(event.kind == "draft" for event in observed)


def _drain_available(subscription):
    events = []
    while event := subscription.get(timeout=0):
        events.append(event)
    return events


def test_schema_repair_restarts_draft_instead_of_concatenating_json(
    harness, history_case, monkeypatch
):
    thread = qa_threads.create(harness.ctx, "paper", history_case)
    question = qa.queue(harness.ctx, thread.id, "Explain the comparison", request_id="repair-draft")
    subscriptions = _capture(harness.ctx, monkeypatch, question.id)
    original = harness.llm.complete
    attempts = []

    def complete(request):
        harness.llm.overrides["ask"] = {
            "statements": [{"text": "Invalid first draft"}]
            if not attempts
            else [{"text": "Repaired draft", "citations": []}]
        }
        attempts.append(request)
        return original(request)

    monkeypatch.setattr(harness.llm, "complete", complete)
    assert run_on_demand(harness.ctx).ok
    drafts = [event.data for event in _drain(subscriptions[0]) if event.kind == "draft"]
    assert "Invalid first draft" in drafts
    assert "" in drafts
    assert drafts[-1] == "Repaired draft"
    assert "Invalid first draft" not in drafts[-1]
    assert qa.answer(harness.ctx, question.id).statements[0].text == "Repaired draft"


def test_subscription_opened_while_queued_receives_live_events(harness, history_case):
    thread = qa_threads.create(harness.ctx, "paper", history_case)
    harness.llm.overrides["ask"] = {
        "statements": [
            {
                "text": "Verified result",
                "citations": [{"paper_id": history_case, "page": 2, "quote": HERE}],
            }
        ]
    }
    question = qa.queue(harness.ctx, thread.id, "Explain the comparison", request_id="queued")
    subscription = harness.ctx.qa_live.subscribe(question.id)
    assert run_on_demand(harness.ctx).ok
    events = _drain(subscription)
    assert events[0].kind == "phase" and events[0].data == "retrieving"
    assert events[-1].kind == "final" and events[-1].data == question.id
