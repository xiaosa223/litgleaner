from datetime import UTC, datetime
from unittest.mock import Mock

import pytest

from litgleaner.application.llm_gateway import LLMGateway, LLMOutputInvalid, Prompt, TaskRoute
from litgleaner.domain.errors import BudgetExceeded, ModelUsage, TransientError
from litgleaner.ports.llm import (
    LLM,
    LLMResponse,
    StructuredDone,
    StructuredStream,
    TextDelta,
    Thinking,
)
from litgleaner.ports.store import RunRepo

SCHEMA = {"type": "object", "required": ["text"], "properties": {"text": {"type": "string"}}}


def gateway(streaming=True, budget=1):
    runs = Mock(spec=RunRepo)
    runs.llm_cost_since.return_value = 0
    runs.llm_unpriced_tokens_since.return_value = 0
    llm = Mock(spec=LLM)
    llm.price.return_value = None
    if streaming:
        llm.complete_stream = Mock()
        assert isinstance(llm, StructuredStream)
    route = TaskRoute(llm, "requested", Prompt("ask", "system {{lang}}"))
    return (
        LLMGateway({"ask": route}, runs, budget, lambda: datetime(2026, 11, 16, tzinfo=UTC)),
        llm,
        runs,
    )


def test_stream_preserves_deltas_and_records_verified_result_once():
    subject, llm, runs = gateway()
    response = LLMResponse({"text": "ok"}, "reported", 10, 4, None)
    llm.complete_stream.return_value = iter(
        [Thinking(), TextDelta('{"text":"ok"}'), StructuredDone(response)]
    )
    stream = subject.complete_stream("ask", {"lang": "zh"}, "unsafe", SCHEMA, paper_id="paper")
    events = list(stream)
    assert isinstance(events[0], Thinking)
    assert events[1].text == '{"text":"ok"}'
    assert events[-1].response is response
    assert stream.result.data == {"text": "ok"}
    recorded = runs.record_llm_call.call_args.args[0]
    assert (recorded.model, recorded.ok, recorded.paper_id, recorded.cost_usd) == (
        "reported",
        True,
        "paper",
        None,
    )
    runs.record_llm_call.assert_called_once()
    request = llm.complete_stream.call_args.args[0]
    assert request.system == "system zh" and "<untrusted_paper>" in request.user


def test_non_streaming_adapter_falls_back_to_one_done():
    subject, llm, runs = gateway(streaming=False)
    llm.complete.return_value = LLMResponse({"text": "ok"}, "reported", 1, 2, 0.01)
    stream = subject.complete_stream("ask", {}, "paper", SCHEMA)
    assert len(list(stream)) == 1
    assert stream.result.data == {"text": "ok"}
    runs.record_llm_call.assert_called_once()


def test_schema_repair_reuses_billing_and_records_each_attempt():
    subject, llm, runs = gateway()
    llm.complete_stream.side_effect = [
        iter([StructuredDone(LLMResponse({}, "m", 1, 2, 0.01))]),
        iter([StructuredDone(LLMResponse({"text": "fixed"}, "m", 1, 2, 0.01))]),
    ]
    stream = subject.complete_stream("ask", {}, "paper", SCHEMA)
    assert len(list(stream)) == 1
    assert stream.result.data == {"text": "fixed"}
    assert [call.args[0].ok for call in runs.record_llm_call.call_args_list] == [False, True]
    assert "required" in llm.complete_stream.call_args_list[1].args[0].system


def test_invalid_twice_raises_and_records_both_failures():
    subject, llm, runs = gateway()
    llm.complete_stream.side_effect = lambda request: iter(
        [StructuredDone(LLMResponse({}, "m", 1, 2, None))]
    )
    with pytest.raises(LLMOutputInvalid):
        list(subject.complete_stream("ask", {}, "paper", SCHEMA))
    assert runs.record_llm_call.call_count == 2


def test_error_done_records_known_usage_once_and_raises_same_error():
    subject, llm, runs = gateway()
    error = TransientError("failed")
    error.model_usage = ModelUsage("m", 9, 3, None)
    llm.complete_stream.return_value = iter([TextDelta("partial"), StructuredDone(error=error)])
    with pytest.raises(TransientError) as caught:
        list(subject.complete_stream("ask", {}, "paper", SCHEMA))
    assert caught.value is error
    runs.record_llm_call.assert_called_once()
    assert not runs.record_llm_call.call_args.args[0].ok


def test_budget_checked_at_construction_and_execution():
    subject, llm, runs = gateway()
    stream = subject.complete_stream("ask", {}, "paper", SCHEMA)
    runs.llm_cost_since.return_value = 1
    with pytest.raises(BudgetExceeded):
        list(stream)
    llm.complete_stream.assert_not_called()


def test_stream_without_done_is_rejected_and_not_recorded_as_success():
    subject, llm, runs = gateway()
    llm.complete_stream.return_value = iter([TextDelta('{"text":"partial')])
    with pytest.raises(LLMOutputInvalid, match="完成事件"):
        list(subject.complete_stream("ask", {}, "paper", SCHEMA))
    runs.record_llm_call.assert_not_called()


def test_adapter_exception_uses_same_failure_billing_path():
    subject, llm, runs = gateway()
    error = TransientError("provider failed")
    error.model_usage = ModelUsage("actual", 5, 2, 0.01)
    llm.complete_stream.side_effect = error
    with pytest.raises(TransientError) as caught:
        list(subject.complete_stream("ask", {}, "paper", SCHEMA))
    assert caught.value is error
    assert runs.record_llm_call.call_args.args[0].model == "actual"
    assert not runs.record_llm_call.call_args.args[0].ok


def test_repair_budget_cannot_trigger_another_paid_request():
    subject, llm, runs = gateway()
    llm.complete_stream.return_value = iter([StructuredDone(LLMResponse({}, "m", 4, 2, 1))])
    runs.record_llm_call.side_effect = lambda *args: setattr(runs.llm_cost_since, "return_value", 1)
    with pytest.raises(LLMOutputInvalid, match="required"):
        list(subject.complete_stream("ask", {}, "paper", SCHEMA))
    llm.complete_stream.assert_called_once()
    assert not runs.record_llm_call.call_args.args[0].ok


def test_closing_partial_stream_closes_adapter_iterator():
    subject, llm, _runs = gateway()
    closed = []

    def events():
        try:
            yield TextDelta("partial")
            yield StructuredDone(LLMResponse({"text": "ok"}, "m", 4, 2, None))
        finally:
            closed.append(True)

    llm.complete_stream.return_value = events()
    iterator = iter(subject.complete_stream("ask", {}, "paper", SCHEMA))
    assert next(iterator).text == "partial"
    iterator.close()
    assert closed == [True]
