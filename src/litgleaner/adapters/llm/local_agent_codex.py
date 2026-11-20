import tempfile
import threading
import time
from collections.abc import Generator
from pathlib import Path
from typing import Any

from litgleaner.adapters.llm.base import relax_schema
from litgleaner.adapters.llm.local_agent_args import (
    _codex_schema,
    _write_images,
    codex_app_server_args,
)
from litgleaner.adapters.llm.local_agent_codex_events import CodexTurn
from litgleaner.adapters.llm.local_agent_output import _Reply
from litgleaner.adapters.llm.local_agent_rpc import RpcProcess
from litgleaner.adapters.llm.local_agent_warm import WARM, IdleTimer
from litgleaner.domain.errors import TransientError
from litgleaner.ports.llm import LLMRequest, TextRequest

_STARTUP_SECONDS = 30
_CLIENT = {"name": "litgleaner", "version": "1"}


class CodexAppServer:
    """常驻一个 codex app-server：懒启动，每题新开临时会话，串行执行，异常即丢弃进程。"""

    def __init__(self, *, idle_seconds: float, line_limit: int) -> None:
        self._serial = threading.Lock()
        self._line_limit = line_limit
        self._server: RpcProcess | None = None
        self._retire = False
        self._idle = IdleTimer(idle_seconds, self.recycle)

    def turn(
        self,
        executable: str,
        request: LLMRequest | TextRequest,
        *,
        effort: str,
        timeout: float,
    ) -> Generator[str, None, _Reply]:
        with self._serial, tempfile.TemporaryDirectory(prefix="litgleaner-agent-") as temporary:
            self._idle.cancel()
            healthy = False
            try:
                deadline = time.monotonic() + timeout
                directory = Path(temporary)
                server, thread = self._open_thread(executable, request, directory, deadline)
                state = CodexTurn(request, thread)
                server.call(
                    "turn/start", _turn_params(request, thread, directory, effort), deadline
                )
                while not state.completed:
                    if delta := state.accept(server.next_message(deadline)):
                        yield delta
                healthy = True
                return state.reply()
            finally:
                if not healthy or self._retire:
                    self._discard()
                self._idle.arm()

    def _open_thread(
        self, executable: str, request: LLMRequest | TextRequest, directory: Path, deadline: float
    ) -> tuple[RpcProcess, str]:
        reused = self._server is not None and self._server.alive
        server = self._ensure(executable, deadline)
        try:
            return server, _start_thread(server, request, directory, deadline)
        except TransientError:
            if not reused:
                raise
        self._discard()
        server = self._ensure(executable, deadline)
        return server, _start_thread(server, request, directory, deadline)

    def _ensure(self, executable: str, deadline: float) -> RpcProcess:
        if self._server is not None and self._server.alive:
            return self._server
        self._discard()
        self._server = RpcProcess(codex_app_server_args(executable), line_limit=self._line_limit)
        WARM.track(self)
        startup = min(deadline, time.monotonic() + _STARTUP_SECONDS)
        self._server.call("initialize", {"clientInfo": _CLIENT}, startup)
        self._server.notify("initialized")
        return self._server

    def recycle(self) -> None:
        if not self._serial.acquire(blocking=False):
            self._retire = True
            return
        try:
            self._discard()
        finally:
            self._serial.release()

    def close(self) -> None:
        self._idle.cancel()
        self._discard()

    def _discard(self) -> None:
        server, self._server, self._retire = self._server, None, False
        WARM.untrack(self)
        if server is not None:
            server.close()


def _start_thread(
    server: RpcProcess, request: LLMRequest | TextRequest, directory: Path, deadline: float
) -> str:
    started = server.call("thread/start", _thread_params(request, directory), deadline)
    thread = started.get("thread")
    if not isinstance(thread, dict) or not isinstance(thread.get("id"), str):
        raise TransientError("Codex 没有返回完整回答，请确认登录状态后重试")
    return str(thread["id"])


def _thread_params(request: LLMRequest | TextRequest, directory: Path) -> dict[str, Any]:
    params: dict[str, Any] = {
        "cwd": str(directory),
        "ephemeral": True,
        "sandbox": "read-only",
        "approvalPolicy": "never",
        "baseInstructions": request.system,
    }
    if request.model and request.model != "default":
        params["model"] = request.model
    return params


def _turn_params(
    request: LLMRequest | TextRequest, thread: str, directory: Path, effort: str
) -> dict[str, Any]:
    inputs: list[dict[str, Any]] = [{"type": "text", "text": request.user}]
    params: dict[str, Any] = {"threadId": thread, "input": inputs, "effort": effort}
    if isinstance(request, LLMRequest):
        for path in _write_images(directory, request.images):
            inputs.append({"type": "localImage", "path": str(path)})
        params["outputSchema"] = _codex_schema(relax_schema(request.schema))
    return params
