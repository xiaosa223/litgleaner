"""常驻服务停止时回收本机 Agent 的预热进程（ADR 0026 第 3 条）。"""

from pathlib import Path

import pytest

from litgleaner.adapters.llm.local_agent import LocalAgentLLM
from litgleaner.infra.config import load_config
from litgleaner.ports.llm import LLMRequest
from litgleaner.service import Service
from tests.e2e.conftest import Harness
from tests.helpers.local_agents import STREAMING, exited, install_fake_agent, logged


def test_stop_closes_warm_agent_processes(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    log = install_fake_agent(monkeypatch, tmp_path)
    monkeypatch.setenv("FAKE_AGENT_FIXTURE", str(STREAMING / "claude_stdin_live.jsonl"))
    client = LocalAgentLLM("local_claude", {"agent": "claude"})
    request = LLMRequest("ask", "default", "system", "question", {"type": "object"})
    assert client.complete(request).data == {"answer": "论文"}
    spare = logged(log, "spawn", at_least=2)[1]["pid"]
    running = Service(load_config(harness.root / "config"), harness.ctx, static_dir=None)
    running.start()
    running.stop()
    assert exited(spare)
