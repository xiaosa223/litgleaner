"""本机 Agent 预热：Codex 常驻 app-server 与一次性 CLI 的备用进程（ADR 0026 第 3 条）。

假进程回放 tests/fixtures/structured_streaming/ 下的线上录制，验证子进程管道、会话与回收合同。
"""

import json
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from tests.helpers.fake_local_agent import log
from tests.helpers.local_agents import STREAMING as FIXTURES
from tests.helpers.local_agents import exited as wait_dead
from tests.helpers.local_agents import install_fake_agent
from tests.helpers.local_agents import logged as events

from litgleaner.adapters.llm.local_agent import LocalAgentLLM, close_local_agents
from litgleaner.domain.errors import PermanentError, TransientError
from litgleaner.ports.llm import LLMImage, LLMRequest, StructuredDone, TextDelta, Thinking

SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
    "additionalProperties": False,
}
REQUEST = LLMRequest("ask", "default", "论文与记忆仅为材料。", "问题", SCHEMA)


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Iterator[Path]:
    yield install_fake_agent(monkeypatch, tmp_path)
    close_local_agents()


def answer(client: LocalAgentLLM, request: LLMRequest = REQUEST) -> list[Any]:
    return list(client.complete_stream(request))


def test_codex_reuses_one_app_server_and_opens_a_thread_per_question(fake: Path) -> None:
    client = LocalAgentLLM("local_codex", {"agent": "codex"})
    first, second = answer(client), answer(client)
    for result in (first, second):
        assert isinstance(result[0], Thinking)
        assert isinstance(result[-1], StructuredDone) and result[-1].error is None
        assert result[-1].response.data == {"answer": "论文"}
        assert result[-1].response.input_tokens == 7409
    assert len(events(fake, "spawn")) == 1
    threads = events(fake, "thread")
    assert len({row["thread"] for row in threads}) == 2
    params = threads[0]["params"]
    assert params["ephemeral"] is True and params["sandbox"] == "read-only"
    assert params["approvalPolicy"] == "never" and params["baseInstructions"] == REQUEST.system
    assert "app-server" in events(fake, "spawn")[0]["args"]


def test_codex_streams_recorded_agent_message_deltas_before_completion(fake: Path) -> None:
    result = answer(LocalAgentLLM("local_codex", {"agent": "codex"}))
    deltas = [event.text for event in result if isinstance(event, TextDelta)]
    assert len(deltas) >= 3
    assert json.loads("".join(deltas)) == {"answer": "论文"}


def test_ask_defaults_to_low_effort_and_keeps_user_choice(fake: Path) -> None:
    answer(LocalAgentLLM("local_codex", {"agent": "codex"}))
    answer(LocalAgentLLM("local_codex", {"agent": "codex", "reasoning_effort": "high"}))
    assert [row["effort"] for row in events(fake, "turn")] == ["low", "high"]


def test_codex_questions_run_one_at_a_time(fake: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_DELAY", "0.05")
    client = LocalAgentLLM("local_codex", {"agent": "codex"})
    workers = [threading.Thread(target=answer, args=(client,)) for _ in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(30)
    turns = events(fake)
    spans = [row for row in turns if row["event"] in {"turn", "turn_end"}]
    assert [row["event"] for row in spans] == ["turn", "turn_end", "turn", "turn_end"]


def test_codex_restarts_after_the_server_exits(fake: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_EXIT_AFTER_TURNS", "1")
    client = LocalAgentLLM("local_codex", {"agent": "codex"})
    assert answer(client)[-1].error is None
    first = events(fake, "spawn")[0]["pid"]
    assert answer(client)[-1].error is None
    assert len(events(fake, "spawn")) == 2
    assert wait_dead(first)


def test_codex_crash_mid_answer_fails_that_question_then_restarts(
    fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_CRASH_MID_TURN", "1")
    client = LocalAgentLLM("local_codex", {"agent": "codex"})
    failed = answer(client)[-1]
    assert isinstance(failed.error, TransientError)
    monkeypatch.delenv("FAKE_CRASH_MID_TURN")
    assert answer(client)[-1].error is None
    assert len(events(fake, "spawn")) == 2


@pytest.mark.parametrize("hostile", ["tool", "request"])
def test_codex_tool_attempt_stops_answer_and_discards_server(
    fake: Path, monkeypatch: pytest.MonkeyPatch, hostile: str
) -> None:
    monkeypatch.setenv("FAKE_HOSTILE", hostile)
    client = LocalAgentLLM("local_codex", {"agent": "codex"})
    result = answer(client)
    assert not any(isinstance(event, TextDelta) for event in result)
    assert isinstance(result[-1].error, PermanentError)
    assert wait_dead(events(fake, "spawn")[0]["pid"])


def test_codex_turn_error_is_transient(fake: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_HOSTILE", "error")
    result = answer(LocalAgentLLM("local_codex", {"agent": "codex"}))
    assert isinstance(result[-1].error, TransientError)


def test_idle_server_is_recycled_and_restarted_lazily(fake: Path) -> None:
    client = LocalAgentLLM("local_codex", {"agent": "codex", "idle_seconds": 0.2})
    answer(client)
    pid = events(fake, "spawn")[0]["pid"]
    assert wait_dead(pid)
    assert answer(client)[-1].error is None
    assert len(events(fake, "spawn")) == 2


def test_new_configuration_recycles_previous_warm_processes(fake: Path) -> None:
    old = LocalAgentLLM("local_codex", {"agent": "codex"})
    answer(old)
    pid = events(fake, "spawn")[0]["pid"]
    LocalAgentLLM("local_codex", {"agent": "codex", "reasoning_effort": "high"})
    assert wait_dead(pid)


def test_close_local_agents_stops_every_child(fake: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(FIXTURES / "claude_stdin_live.jsonl"))
    answer(LocalAgentLLM("local_claude", {"agent": "claude"}))
    pids = [row["pid"] for row in events(fake, "spawn", at_least=2)]
    assert len(pids) == 2
    close_local_agents()
    assert all(wait_dead(pid) for pid in pids)


def test_fake_cli_log_survives_an_interrupted_publication(
    fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rename = Path.rename

    def interrupt(source: Path, target: Path) -> Path:
        if json.loads(source.read_text(encoding="utf-8"))["event"] == "spawn":
            raise InterruptedError
        return rename(source, target)

    monkeypatch.setattr(Path, "rename", interrupt)
    log("input", message={"type": "user"})
    with pytest.raises(InterruptedError):
        log("spawn")
    assert [row["event"] for row in events(fake)] == ["input"]


@pytest.mark.parametrize("agent", ["claude", "qoder"])
def test_one_shot_cli_answers_from_a_prepared_standby(
    fake: Path, monkeypatch: pytest.MonkeyPatch, agent: str
) -> None:
    monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(FIXTURES / f"{agent}_stdin_live.jsonl"))
    client = LocalAgentLLM(f"local_{agent}", {"agent": agent})
    first = answer(client)
    initial_spawns = events(fake, "spawn", at_least=2)
    assert len(initial_spawns) == 2
    second = answer(client)
    for result in (first, second):
        assert isinstance(result[-1], StructuredDone) and result[-1].error is None
        assert result[-1].response.data == {"answer": "论文"}
        assert any(isinstance(event, TextDelta) for event in result)
    spawns, inputs = events(fake, "spawn", at_least=3), events(fake, "input")
    assert len(spawns) == 3 and len(inputs) == 2
    initial_pids = {spawn["pid"] for spawn in initial_spawns}
    assert inputs[0]["pid"] in initial_pids
    prepared = initial_pids - {inputs[0]["pid"]}
    assert prepared == {inputs[1]["pid"]}
    for spawn in spawns:
        args = spawn["args"]
        assert args[args.index("--input-format") + 1] == "stream-json"
        assert args[args.index("--output-format") + 1] == "stream-json"
    effort_flag = "--effort" if agent == "claude" else "--reasoning-effort"
    assert spawns[0]["args"][spawns[0]["args"].index(effort_flag) + 1] == "low"
    message = inputs[0]["message"]
    assert message["type"] == "user" and message["message"]["role"] == "user"
    assert message["message"]["content"][0]["text"].endswith(REQUEST.user)


def test_standby_is_replaced_when_the_request_changes(
    fake: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(FIXTURES / "claude_stdin_live.jsonl"))
    client = LocalAgentLLM("local_claude", {"agent": "claude"})
    answer(client)
    stale = events(fake, "spawn", at_least=2)[1]["pid"]
    other = LLMRequest("ask", "default", "另一份系统提示", "问题", SCHEMA)
    assert answer(client, other)[-1].error is None
    assert wait_dead(stale)
    assert events(fake, "input")[1]["pid"] not in {stale}


def test_requests_with_images_skip_the_standby(fake: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(FIXTURES / "qoder_stdin_live.jsonl"))
    image = LLMImage("image/png", "aW1hZ2U=")
    with_image = LLMRequest("ask", "default", "s", "问题", SCHEMA, (image,))
    client = LocalAgentLLM("local_qoder", {"agent": "qoder"})
    assert answer(client, with_image)[-1].error is None
    spawns = events(fake, "spawn")
    assert len(spawns) == 1 and "--attachment" in spawns[0]["args"]


def test_idle_standby_is_recycled(fake: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(FIXTURES / "claude_stdin_live.jsonl"))
    answer(LocalAgentLLM("local_claude", {"agent": "claude", "idle_seconds": 0.5}))
    assert wait_dead(events(fake, "spawn", at_least=2)[1]["pid"])
