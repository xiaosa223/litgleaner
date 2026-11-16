from dataclasses import replace

import pytest
from fastapi.responses import StreamingResponse

from litgleaner.application import qa, qa_threads, qa_views
from litgleaner.application.qa_live import QALive
from litgleaner.domain.errors import PermanentError
from litgleaner.server import qa as qa_routes
from tests.e2e.test_qa_history_context import history_case
from tests.e2e.test_qa_server import _submit, question_ui

__all__ = ["history_case", "question_ui"]


@pytest.mark.parametrize("failure", ["missing_question", "missing_context", "answered"])
def test_ask_finishes_live_registration_on_early_exit(harness, history_case, monkeypatch, failure):
    thread = qa_threads.create(harness.ctx, "paper", history_case)
    question = qa.queue(harness.ctx, thread.id, "Explain", request_id="cleanup")
    subscription = harness.ctx.qa_live.subscribe(question.id)
    payload = {"question_id": question.id}
    if failure == "missing_question":
        monkeypatch.setattr(harness.ctx.store.qa, "question", lambda identifier: None)
    if failure == "answered":
        monkeypatch.setattr(harness.ctx.store.qa, "answer", lambda identifier: object())
        qa.AskStage().process(harness.ctx, payload)
    else:
        with pytest.raises(PermanentError):
            qa.AskStage().process(harness.ctx, payload)
    while subscription.get(0) is not None:
        pass
    assert subscription.closed
    assert harness.ctx.qa_live.subscribe(question.id).get(0).kind == "not_live"


@pytest.mark.parametrize("state", ["configuration_required", "budget_exceeded", "failed", "done"])
def test_sse_rejects_nonexecutable_question(question_ui, monkeypatch, state):
    harness, thread_id, client, csrf = question_ui
    question_id = _submit(client, thread_id, csrf)["question"]["id"]
    item = qa_views.question(harness.ctx, question_id)
    monkeypatch.setattr(qa_views, "view", lambda ctx, question: qa_views.QAView(item, None, state))
    captured = []

    def response(subscription):
        captured.append(subscription.get(0))
        subscription.close()
        return StreamingResponse(iter(()))

    monkeypatch.setattr(qa_routes, "qa_sse_response", response)
    assert client.get(f"/api/qa/questions/{question_id}/events").status_code == 200
    assert captured[0].kind == "not_live"


def test_process_protects_live_question_before_storage_checks(harness, history_case, monkeypatch):
    ctx = replace(harness.ctx, qa_live=QALive(max_questions=1))
    thread = qa_threads.create(ctx, "paper", history_case)
    question = qa.queue(ctx, thread.id, "Explain", request_id="protect")
    subscription = ctx.qa_live.subscribe(question.id)

    def answer(identifier):
        ctx.qa_live.start("competing")

    monkeypatch.setattr(ctx.store.qa, "answer", answer)
    with pytest.raises(PermanentError):
        qa.AskStage().process(ctx, {"question_id": question.id})
    assert subscription.get(0).kind == "error"
