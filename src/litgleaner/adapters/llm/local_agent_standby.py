import json
import shutil
import subprocess
import tempfile
import threading
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path

from litgleaner.adapters.llm.local_agent_args import CliAgent, build_args
from litgleaner.adapters.llm.local_agent_events import AgentEvents
from litgleaner.adapters.llm.local_agent_output import _Reply
from litgleaner.adapters.llm.local_agent_process import ProcessIO, _kill_tree, process_lines
from litgleaner.adapters.llm.local_agent_warm import WARM, IdleTimer
from litgleaner.ports.llm import LLMRequest, TextRequest

Launch = Callable[[Path], list[str]]


@dataclass(frozen=True)
class StandbyKey:
    executable: str
    agent: CliAgent
    model: str
    effort: str
    system: str
    schema: str | None


@dataclass(frozen=True)
class Spare:
    key: StandbyKey | None
    process: ProcessIO
    directory: Path

    def discard(self) -> None:
        self.process.close()
        shutil.rmtree(self.directory, ignore_errors=True)


class Standby:
    """一次性 CLI 的备用进程：先启动并等待 stream-json 输入，用掉后立即补一个同参数的。"""

    def __init__(self, *, idle_seconds: float, limit: int) -> None:
        self._limit = limit
        self._active: set[subprocess.Popen[bytes]] = set()
        self._lock = threading.Lock()
        self._guard = threading.Lock()
        self._spare: Spare | None = None
        self._idle = IdleTimer(idle_seconds, self.recycle)

    def take(self, key: StandbyKey, launch: Launch) -> Spare:
        with self._guard:
            spare, self._spare = self._spare, None
            if spare is not None and (spare.key != key or not spare.process.alive):
                spare.discard()
                spare = None
            current = spare or self.launch(None, launch)
            self._spare = self.launch(key, launch)
        self._idle.cancel()
        return current

    def rest(self) -> None:
        self._idle.arm()

    def launch(self, key: StandbyKey | None, launch: Launch) -> Spare:
        directory = Path(tempfile.mkdtemp(prefix="litgleaner-agent-"))
        try:
            process = ProcessIO(
                launch(directory),
                cwd=directory,
                text=None,
                limit=self._limit,
                active=self._active,
                lock=self._lock,
            )
        except BaseException:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        WARM.track(self)
        return Spare(key, process, directory)

    def recycle(self) -> None:
        self._idle.cancel()
        with self._guard:
            spare, self._spare = self._spare, None
        WARM.untrack(self)
        if spare is not None:
            spare.discard()

    def close(self) -> None:
        self.recycle()
        with self._lock:
            running = list(self._active)
        for process in running:
            _kill_tree(process)


def cli_turn(
    standby: Standby,
    executable: str,
    agent: CliAgent,
    request: LLMRequest | TextRequest,
    *,
    effort: str,
    timeout: float,
) -> Generator[str, None, _Reply]:
    def launch(directory: Path) -> list[str]:
        return build_args(executable, agent, directory, request, reasoning_effort=effort)

    if isinstance(request, LLMRequest) and request.images:
        spare = standby.launch(None, launch)
    else:
        spare = standby.take(_key(executable, agent, request, effort), launch)
    state = AgentEvents(agent, request)
    spare.process.send(_message(agent, request))
    lines = process_lines(spare.process, timeout)
    try:
        for line in lines:
            if delta := state.accept(line):
                yield delta
    finally:
        lines.close()
        spare.discard()
        standby.rest()
    return state.finish()


def _key(
    executable: str, agent: CliAgent, request: LLMRequest | TextRequest, effort: str
) -> StandbyKey:
    schema = json.dumps(request.schema, sort_keys=True) if isinstance(request, LLMRequest) else None
    return StandbyKey(executable, agent, request.model, effort, request.system, schema)


def _message(agent: CliAgent, request: LLMRequest | TextRequest) -> str:
    text = f"论文问答输入：\n{request.user}" if agent == "qoder" else request.user
    content = [{"type": "text", "text": text}]
    message = {"type": "user", "message": {"role": "user", "content": content}}
    return json.dumps(message, ensure_ascii=False) + "\n"
