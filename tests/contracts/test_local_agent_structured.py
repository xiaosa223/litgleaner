import json
import sys
from pathlib import Path

import pytest

from litgleaner.adapters.llm import local_agent as module
from litgleaner.adapters.llm.local_agent import LocalAgentLLM
from litgleaner.adapters.llm.local_agent_args import build_args
from litgleaner.application.qa_schema import ANSWER_SCHEMA
from litgleaner.ports.llm import LLMRequest, StructuredDone, TextDelta, Thinking

FIXTURES = Path(__file__).parents[1] / "fixtures" / "structured_streaming"
REQUEST = LLMRequest("ask", "default", "system", "question", {"type": "object"})


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_cli_structured_stream_events(monkeypatch, tmp_path, agent):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(module, "_executable", lambda _: "/fake/agent")
    seen = []

    def lines(args, **kwargs):
        seen.extend(args)
        yield from (FIXTURES / f"{agent}.jsonl").read_text().splitlines()

    monkeypatch.setattr(module, "_run_lines", lines)
    events = list(LocalAgentLLM("agent", {"agent": agent}).complete_stream(REQUEST))
    assert isinstance(events[0], Thinking)
    text = "".join(event.text for event in events if isinstance(event, TextDelta))
    assert json.loads(text) == {"answer": "论文"}
    done = events[-1]
    assert isinstance(done, StructuredDone) and done.error is None
    assert done.response.data == {"answer": "论文"}
    assert done.response.input_tokens == 100
    if agent == "claude":
        assert seen[seen.index("--output-format") + 1] == "stream-json"
        assert "--verbose" in seen and "--include-partial-messages" in seen
    else:
        assert "--json" in seen and "--output-schema" in seen


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_cli_tool_events_never_reach_draft(monkeypatch, agent):
    monkeypatch.setattr(module, "_executable", lambda _: "/fake/agent")
    event = (
        {"type": "assistant", "message": {"content": [{"type": "tool_use"}]}}
        if agent == "claude"
        else {"type": "item.started", "item": {"type": "command_execution"}}
    )
    monkeypatch.setattr(
        module, "_run_lines", lambda *a, **kw: (line for line in [json.dumps(event)])
    )
    events = list(LocalAgentLLM("agent", {"agent": agent}).complete_stream(REQUEST))
    assert not any(isinstance(event, TextDelta) for event in events)
    assert isinstance(events[-1], StructuredDone) and events[-1].error is not None


def test_subprocess_lines_arrive_before_process_exit(tmp_path):
    lines = module._run_lines(
        [sys.executable, "-u", "-c", "import time; print('first'); time.sleep(10)"],
        cwd=tmp_path,
        timeout=2,
    )
    assert next(lines) == "first"
    lines.close()


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_cli_bad_final_json_keeps_reported_usage(monkeypatch, tmp_path, agent):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(module, "_executable", lambda _: "/fake/agent")
    events = (
        [
            {
                "type": "result",
                "is_error": False,
                "result": "bad",
                "usage": {
                    "input_tokens": 100,
                    "output_tokens": 20,
                },
            }
        ]
        if agent == "claude"
        else [
            {"type": "item.completed", "item": {"type": "agent_message", "text": "bad"}},
            {"type": "turn.completed", "usage": {"input_tokens": 100, "output_tokens": 20}},
        ]
    )
    monkeypatch.setattr(
        module, "_run_lines", lambda *a, **kw: (json.dumps(event) for event in events)
    )
    result = list(LocalAgentLLM("agent", {"agent": agent}).complete_stream(REQUEST))[-1]
    assert isinstance(result, StructuredDone) and result.error is not None
    assert result.error.model_usage is not None
    assert result.error.model_usage.input_tokens == 100


def test_structured_cli_close_cleans_process_tree(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(module, "_executable", lambda _: "/fake/agent")
    closed = []

    def lines(*args, **kwargs):
        try:
            yield json.dumps(
                {
                    "type": "item.updated",
                    "item": {
                        "type": "agent_message",
                        "text": '{"answer":',
                    },
                }
            )
            pytest.fail("调用者关闭流后不得继续读取")
        finally:
            closed.append(True)

    monkeypatch.setattr(module, "_run_lines", lines)
    stream = LocalAgentLLM("agent", {"agent": "codex"}).complete_stream(REQUEST)
    assert isinstance(next(stream), Thinking)
    assert isinstance(next(stream), TextDelta)
    stream.close()
    assert closed == [True]


def test_codex_sends_a_strict_nested_ask_schema_without_changing_local_validation(tmp_path):
    request = LLMRequest("ask", "default", "system", "question", ANSWER_SCHEMA)
    args = build_args("/fake/codex", "codex", tmp_path, request)
    wire = json.loads(Path(args[args.index("--output-schema") + 1]).read_text())
    statement = wire["properties"]["statements"]["items"]
    assert set(statement["required"]) == set(statement["properties"]), (
        "Codex strict output requires every wire property, including optional citation arrays"
    )
    assert "uniqueItems" not in statement["properties"]["mentioned_paper_ids"]
    assert ANSWER_SCHEMA["properties"]["statements"]["items"]["required"] == ["text", "citations"]


def test_completed_codex_turn_closes_stream_without_waiting_for_process_exit(monkeypatch, tmp_path):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(module, "_executable", lambda _: "/fake/agent")
    closed = []

    def lines(*args, **kwargs):
        try:
            yield from (FIXTURES / "codex.jsonl").read_text().splitlines()
            pytest.fail("Codex turn.completed must release the process before waiting for EOF")
        finally:
            closed.append(True)

    monkeypatch.setattr(module, "_run_lines", lines)
    result = list(LocalAgentLLM("agent", {"agent": "codex"}).complete_stream(REQUEST))[-1]
    assert isinstance(result, StructuredDone) and result.error is None
    assert result.response is not None and result.response.input_tokens == 100
    assert closed == [True]
