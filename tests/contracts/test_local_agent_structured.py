import json
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from tests.helpers.local_agents import STREAMING as FIXTURES
from tests.helpers.local_agents import exited, install_fake_agent, logged, write_stream

from litgleaner.adapters.llm import local_agent as module
from litgleaner.adapters.llm.local_agent import LocalAgentLLM, close_local_agents
from litgleaner.adapters.llm.local_agent_codex import _turn_params
from litgleaner.adapters.llm.local_agent_process import ProcessIO, process_lines
from litgleaner.application.qa_schema import ANSWER_SCHEMA
from litgleaner.ports.llm import LLMRequest, StructuredDone, TextDelta, Thinking

REQUEST = LLMRequest("ask", "default", "system", "question", {"type": "object"})


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    yield install_fake_agent(monkeypatch, tmp_path)
    close_local_agents()


@pytest.mark.parametrize("agent", ["claude", "codex", "qoder"])
def test_cli_structured_stream_events(fake, monkeypatch, agent):
    if agent != "codex":
        monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(FIXTURES / f"{agent}.jsonl"))
    events = list(LocalAgentLLM("agent", {"agent": agent}).complete_stream(REQUEST))
    assert isinstance(events[0], Thinking)
    text = "".join(event.text for event in events if isinstance(event, TextDelta))
    assert json.loads(text) == {"answer": "论文"}
    done = events[-1]
    assert isinstance(done, StructuredDone) and done.error is None
    assert done.response.data == {"answer": "论文"}
    assert done.response.input_tokens == (7409 if agent == "codex" else 100)
    seen = logged(fake, "spawn")[0]["args"]
    if agent == "claude":
        assert seen[seen.index("--output-format") + 1] == "stream-json"
        assert "--verbose" in seen and "--include-partial-messages" in seen
    elif agent == "codex":
        assert seen[0] == "app-server" and logged(fake, "turn")[0]["schema"] is True
    else:
        assert seen[seen.index("--output-format") + 1] == "stream-json"
        assert "--include-partial-messages" in seen
        assert done.response.model == "local:qoder/auto"


@pytest.mark.parametrize(
    "event",
    [
        {"type": "system", "subtype": "init", "tools": ["Bash"]},
        {"type": "system", "subtype": "init", "mcp_servers": [{"name": "personal"}]},
        {"type": "system", "subtype": "init", "plugins": [{"name": "personal"}]},
        {"type": "system", "subtype": "hook_started"},
        {"type": "assistant", "message": {"content": [{"type": "tool_use"}]}},
        {
            "type": "stream_event",
            "event": {
                "type": "content_block_start",
                "content_block": {"type": "tool_use", "name": "StructuredOutput"},
            },
        },
        {"type": "result", "subtype": "error_during_execution", "is_error": True},
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": '{"answer":"do not show"}',
            "permission_denials": [{"tool_name": "Bash"}],
        },
    ],
)
def test_qoder_rejects_unsafe_or_failed_events_on_both_paths(fake, monkeypatch, tmp_path, event):
    fixture = (FIXTURES / "qoder.jsonl").read_text().splitlines()
    prefix = (
        [json.dumps({**json.loads(fixture[0]), **event})]
        if event.get("subtype") == "init"
        else [fixture[0], json.dumps(event)]
    )
    monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(write_stream(tmp_path, [*prefix, fixture[-1]])))
    client = LocalAgentLLM("agent", {"agent": "qoder"})
    with pytest.raises(module.LitGleanerError):
        client.complete(REQUEST)
    streamed = list(client.complete_stream(REQUEST))
    assert not any(isinstance(event, TextDelta) for event in streamed)
    assert isinstance(streamed[-1], StructuredDone) and streamed[-1].error is not None


@pytest.mark.parametrize("missing", ["init", "result"])
def test_qoder_requires_init_and_final_result(fake, monkeypatch, tmp_path, missing):
    lines = (FIXTURES / "qoder.jsonl").read_text().splitlines()
    truncated = lines[1:] if missing == "init" else lines[:-1]
    monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(write_stream(tmp_path, truncated)))
    client = LocalAgentLLM("agent", {"agent": "qoder"})
    with pytest.raises(module.TransientError):
        client.complete(REQUEST)


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_cli_tool_events_never_reach_draft(fake, monkeypatch, tmp_path, agent):
    tool_use = {"type": "assistant", "message": {"content": [{"type": "tool_use"}]}}
    monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(write_stream(tmp_path, [tool_use])))
    monkeypatch.setenv("FAKE_HOSTILE", "tool")
    events = list(LocalAgentLLM("agent", {"agent": agent}).complete_stream(REQUEST))
    assert not any(isinstance(event, TextDelta) for event in events)
    assert isinstance(events[-1], StructuredDone) and events[-1].error is not None


def test_subprocess_lines_arrive_before_process_exit(tmp_path):
    process = ProcessIO(
        [sys.executable, "-u", "-c", "import time; print('first'); time.sleep(10)"],
        cwd=tmp_path,
        text="",
        limit=4096,
        active=None,
        lock=None,
    )
    lines = process_lines(process, 2)
    assert next(lines) == "first"
    lines.close()
    assert not process.alive


def _bad_final(agent: str) -> list[dict]:
    if agent == "claude":
        usage = {"input_tokens": 100, "output_tokens": 20}
        return [{"type": "result", "is_error": False, "result": "bad", "usage": usage}]
    thread = "01a1f69e-4fd6-78f2-be79-ec8221b1c4ac"
    item = {"type": "agentMessage", "id": "m", "phase": "final_answer", "text": "bad"}
    usage = {"total": {"inputTokens": 100, "outputTokens": 20}}
    return [
        {"method": "item/completed", "params": {"threadId": thread, "item": item}},
        {
            "method": "thread/tokenUsage/updated",
            "params": {"threadId": thread, "tokenUsage": usage},
        },
        {
            "method": "turn/completed",
            "params": {"threadId": thread, "turn": {"status": "completed"}},
        },
    ]


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_cli_bad_final_json_keeps_reported_usage(fake, monkeypatch, tmp_path, agent):
    stream = write_stream(tmp_path, _bad_final(agent))
    monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(stream))
    monkeypatch.setenv("FAKE_TURN_FIXTURE", str(stream))
    result = list(LocalAgentLLM("agent", {"agent": agent}).complete_stream(REQUEST))[-1]
    assert isinstance(result, StructuredDone) and result.error is not None
    assert result.error.model_usage is not None
    assert result.error.model_usage.input_tokens == 100


@pytest.mark.parametrize("agent", ["claude", "codex"])
def test_closing_the_stream_stops_the_agent_process(fake, monkeypatch, tmp_path, agent):
    partial = (FIXTURES / "claude.jsonl").read_text().splitlines()[:-1]
    monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(write_stream(tmp_path, partial)))
    monkeypatch.setenv("FAKE_HANG", "1")
    monkeypatch.setenv("FAKE_DELAY", "5")
    stream = LocalAgentLLM("agent", {"agent": agent}).complete_stream(REQUEST)
    assert isinstance(next(stream), Thinking)
    assert isinstance(next(stream), TextDelta)
    stream.close()
    used = logged(fake, "input" if agent == "claude" else "turn")[0]["pid"]
    assert exited(used)


def test_codex_sends_a_strict_nested_ask_schema_without_changing_local_validation(tmp_path):
    request = LLMRequest("ask", "default", "system", "question", ANSWER_SCHEMA)
    wire = _turn_params(request, "thread", tmp_path, "low")["outputSchema"]
    statement = wire["properties"]["statements"]["items"]
    assert set(statement["required"]) == set(statement["properties"]), (
        "Codex strict output requires every wire property, including optional citation arrays"
    )
    assert "uniqueItems" not in statement["properties"]["mentioned_paper_ids"]
    assert ANSWER_SCHEMA["properties"]["statements"]["items"]["required"] == ["text", "citations"]
