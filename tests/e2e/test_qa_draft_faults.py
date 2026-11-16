from litgleaner.application import qa, qa_threads
from litgleaner.application.pipeline import run_on_demand
from litgleaner.ports.llm import StructuredDone, TextDelta
from tests.e2e.test_qa_history_context import history_case

__all__ = ["history_case"]


def test_malformed_draft_keeps_consuming_response_and_bills_the_final_usage(
    harness, history_case, monkeypatch
):
    thread = qa_threads.create(harness.ctx, "paper", history_case)
    question = qa.queue(harness.ctx, thread.id, "Explain", request_id="malformed-draft")

    def stream(request):
        response = harness.llm.complete(request)
        yield TextDelta(r'{"statements":[{"text":"bad\q"}]}')
        yield StructuredDone(response)

    monkeypatch.setattr(harness.llm, "complete_stream", stream)
    before = harness.ctx.store.runs.llm_cost_for_paper(history_case)
    assert run_on_demand(harness.ctx).ok
    assert qa.answer(harness.ctx, question.id) is not None
    assert harness.ctx.store.runs.llm_cost_for_paper(history_case) > before
    assert harness.llm_calls("ask") == 1
