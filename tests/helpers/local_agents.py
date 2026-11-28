import ctypes
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from litgleaner.adapters.llm import codex_session, local_agent, local_agent_args

FAKE = Path(__file__).with_name("fake_local_agent.py")
STREAMING = Path(__file__).parents[1] / "fixtures" / "structured_streaming"


def install_fake_agent(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    if sys.platform == "win32":
        executable = tmp_path / "agent.cmd"
        executable.write_text("@echo off\r\n", encoding="utf-8")
        for module in (local_agent, local_agent_args, codex_session):
            monkeypatch.setattr(
                module, "_launch_prefix", lambda *_args: [sys.executable, str(FAKE)]
            )
    else:
        executable = tmp_path / "agent"
        executable.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n')
        executable.chmod(0o755)
    log = tmp_path / "agent.log"
    monkeypatch.setenv("FAKE_AGENT_LOG", str(log))
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    monkeypatch.setattr(local_agent, "_executable", lambda _: str(executable))
    return log


def write_stream(tmp_path: Path, events: list[dict[str, Any]] | list[str]) -> Path:
    target = tmp_path / "stream.jsonl"
    lines = [item if isinstance(item, str) else json.dumps(item) for item in events]
    target.write_text("\n".join(lines) + "\n")
    return target


def logged(log: Path, kind: str | None = None, *, at_least: int = 0) -> list[dict[str, Any]]:
    deadline = time.monotonic() + 5
    while True:
        lines = log.read_text().splitlines() if log.exists() else []
        rows = [json.loads(line) for line in lines]
        found = [row for row in rows if kind is None or row["event"] == kind]
        if len(found) >= at_least or time.monotonic() > deadline:
            return found
        time.sleep(0.02)


def _pid_alive(pid: int) -> bool:
    if sys.platform == "win32":
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            return (
                bool(kernel32.GetExitCodeProcess(handle, ctypes.byref(code))) and code.value == 259
            )
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def exited(pid: int) -> bool:
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        if not _pid_alive(pid):
            return True
        time.sleep(0.02)
    return False
