import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from litgleaner import cli_shared
from litgleaner.adapters.llm import acp_presets, local_agent
from litgleaner.adapters.llm.acp import AcpLLM, _tokens
from litgleaner.adapters.llm.local_agent import LocalAgentLLM, discover_agents
from litgleaner.domain.errors import ConfigError, PermanentError, TransientError
from litgleaner.infra.config import LLMFile
from litgleaner.ports.llm import (
    LLMRequest,
    StreamDone,
    StructuredDone,
    TextDelta,
    TextRequest,
    Thinking,
)

SCRIPT = Path(__file__).parents[1] / "fixtures/acp/server.py"
REQUEST = LLMRequest("ask", "test-model", "system", "question", {"type": "object"})
TEXT = TextRequest("ask", "test-model", "system", "question")


@pytest.fixture(autouse=True)
def no_login_shell(monkeypatch):
    monkeypatch.setattr(
        "litgleaner.adapters.llm.acp.process_environment", lambda _preset: dict(os.environ)
    )


def client(tmp_path, scenario="normal", **options):
    return AcpLLM(
        "test",
        {
            "preset": "custom",
            "command": sys.executable,
            "args": [str(SCRIPT), scenario, str(tmp_path / "rpc.jsonl")],
            "timeout_seconds": 2,
            **options,
        },
        data_dir=tmp_path,
    )


@pytest.mark.parametrize("scenario", ["normal", "plan", "malformed", "permission"])
def test_handshake_sandbox_modes_permission_and_structured_reply(tmp_path, scenario):
    adapter = client(tmp_path, scenario)
    response = adapter.complete(REQUEST)
    assert response.data == {"answer": "safe"}
    assert (response.input_tokens, response.output_tokens, response.cost_usd) == (12, 5, None)
    messages = [json.loads(line) for line in (tmp_path / "rpc.jsonl").read_text().splitlines()]
    methods = [message["method"] for message in messages if "method" in message]
    assert methods == ["initialize", "session/new", "session/set_mode", "session/prompt"]
    assert "system" in messages[3]["params"]["prompt"][0]["text"]
    assert "question" in messages[3]["params"]["prompt"][0]["text"]
    if scenario == "permission":
        assert messages[-1]["result"] == {"outcome": {"outcome": "cancelled"}}
    adapter.close()


def test_stream_and_structured_stream_only_release_complete_answer(tmp_path):
    adapter = client(tmp_path)
    events = list(adapter.stream(TEXT))
    assert isinstance(events[0], Thinking)
    assert events[1] == TextDelta('{"answer":"safe"}')
    assert isinstance(events[2], StreamDone)
    structured = list(adapter.complete_stream(REQUEST))
    assert isinstance(structured[0], Thinking)
    assert isinstance(structured[-1], StructuredDone)
    assert structured[-1].response.data == {"answer": "safe"}


def _running(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("scenario", ["tool_call", "tool_call_update"])
@pytest.mark.parametrize("entry", ["complete", "stream", "complete_stream"])
def test_tool_circuit_breaker_discards_text_and_kills_tree(tmp_path, scenario, entry):
    adapter = client(tmp_path, scenario)
    seen = []
    with pytest.raises(PermanentError, match=r"^local_agent_tool_call_blocked$"):
        if entry == "complete":
            adapter.complete(REQUEST)
        else:
            request = TEXT if entry == "stream" else REQUEST
            for event in getattr(adapter, entry)(request):
                seen.append(event)
    assert not any(isinstance(event, TextDelta | StructuredDone | StreamDone) for event in seen)
    pid = int((tmp_path / "rpc.pid").read_text())
    if os.name != "nt":
        deadline = time.monotonic() + 3
        while _running(pid) and time.monotonic() < deadline:
            time.sleep(0.02)
        if _running(pid):
            os.kill(pid, signal.SIGKILL)
        assert not _running(pid)
    assert not adapter._active


@pytest.mark.parametrize("scenario", ["timeout", "eof", "cancelled"])
def test_incomplete_turn_never_leaks_partial_output(tmp_path, scenario):
    adapter = client(tmp_path, scenario, timeout_seconds=0.3)
    seen = []
    with pytest.raises(TransientError):
        seen.extend(adapter.stream(TEXT))
    assert not any(isinstance(event, TextDelta) for event in seen)
    assert not adapter._active


def test_non_ask_rejected_by_config_and_runtime(tmp_path):
    with pytest.raises(ValidationError, match="acp_ask_only"):
        LLMFile.model_validate(
            {
                "providers": {"local": {"adapter": "acp"}},
                "tasks": {
                    "extract": {"provider": "local", "model": "default", "prompt": "extract"}
                },
            }
        )
    with pytest.raises(PermanentError, match="本机 Agent 只用于论文问答"):
        client(tmp_path).complete(LLMRequest("extract", "default", "", "", {}))
    assert not (tmp_path / "acp-empty").exists()


def test_custom_validation_and_daily_limit(tmp_path):
    with pytest.raises(ConfigError):
        AcpLLM("test", {"preset": "custom", "command": " "}, data_dir=tmp_path)
    adapter = client(tmp_path, max_calls_per_day=1)
    adapter.complete(REQUEST)
    with pytest.raises(PermanentError, match="每日调用"):
        adapter.complete(REQUEST)


def test_discovery_and_local_agent_routing(tmp_path, monkeypatch):
    monkeypatch.setattr(
        local_agent,
        "_executable",
        lambda command: (
            sys.executable if command in {"codex-acp", "claude-agent-acp", "dsh"} else None
        ),
    )
    monkeypatch.setattr(local_agent, "_run", lambda *args, **kwargs: (0, "ACP 1.0", ""))
    agents = {agent.id: agent for agent in discover_agents()}
    for agent in acp_presets.AGENTS:
        assert agents[agent].installed and agents[agent].supported
        assert agents[agent].version == "ACP 1.0"
    monkeypatch.setitem(
        acp_presets.PRESETS,
        "codex",
        (sys.executable, (str(SCRIPT), "normal", str(tmp_path / "rpc.jsonl"))),
    )
    adapter = LocalAgentLLM("local", {"agent": "acp_codex", "data_dir": str(tmp_path)})
    assert adapter.complete(REQUEST).data == {"answer": "safe"}
    assert isinstance(list(adapter.stream(TEXT))[-1], StreamDone)
    assert isinstance(list(adapter.complete_stream(REQUEST))[-1], StructuredDone)
    adapter.close()


def test_path_merge_and_read_only_harness_environment(monkeypatch):
    monkeypatch.setenv("PATH", "/existing/bin")
    monkeypatch.setenv("DSH_PERMISSION_MODE", "unsafe")
    monkeypatch.setattr(
        acp_presets.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(
            args, 0, stdout="shell greeting\nLITGLEANER_PATH=/login/bin:/existing/bin:\n"
        ),
    )
    env = acp_presets.process_environment("deepseek_harness")
    assert env["DSH_PERMISSION_MODE"] == "read-only"
    if os.name != "nt":
        assert env["PATH"] == "/existing/bin:/login/bin"
    assert acp_presets.PRESETS["deepseek_harness"] == ("dsh", ("--profile", "acp"))


def test_windows_npm_wrapper_launches_node_directly(tmp_path, monkeypatch):
    wrapper = tmp_path / "codex-acp.cmd"
    wrapper.write_text("npm wrapper")
    script = tmp_path / "node_modules/@zed-industries/codex-acp/dist/index.js"
    script.parent.mkdir(parents=True)
    script.touch()
    monkeypatch.setattr(
        acp_presets,
        "executable",
        lambda command, _env: str(wrapper) if command == "codex-acp" else "/safe/node",
    )
    assert acp_presets.launch_command("codex-acp", (), {}) == ["/safe/node", str(script)]


def test_token_fallback_and_zero_daily_limit(tmp_path):
    assert _tokens({}, "inputTokens", "12345678") == 2
    assert _tokens({"outputTokens": 42}, "outputTokens", "answer") == 42
    assert _tokens({"outputTokens": True}, "outputTokens", "") == 1
    with pytest.raises(PermanentError, match="每日调用"):
        client(tmp_path, max_calls_per_day=0).complete(REQUEST)
    assert not (tmp_path / "rpc.jsonl").exists()


def test_doctor_warns_for_optional_missing_executables(monkeypatch):
    monkeypatch.setattr(cli_shared, "process_environment", lambda _: {})
    monkeypatch.setattr(cli_shared, "executable", lambda *args: None)
    config = SimpleNamespace(llm=SimpleNamespace(providers={}))
    warnings = cli_shared.acp_warnings(config)
    assert len(warnings) == 3
    assert all("仅影响" in warning for warning in warnings)


def test_custom_node_wrapper_uses_quoted_entry_not_shell(tmp_path):
    wrapper = tmp_path / "dsh.cmd"
    wrapper.write_text('"%dp0%\\node_modules\\harness\\bin\\cli.mjs" %*')
    script = tmp_path / "node_modules/harness/bin/cli.mjs"
    script.parent.mkdir(parents=True)
    script.touch()
    assert acp_presets._node_entry(wrapper) == script
