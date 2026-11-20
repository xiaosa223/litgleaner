import json
import queue
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from contextlib import suppress
from pathlib import Path
from typing import Any

from litgleaner.adapters.llm.local_agent_process import _kill_tree, spawn
from litgleaner.domain.errors import PermanentError, TransientError

_EXITED = "Codex 进程已退出，请重新提问"
_TIMEOUT = "Agent 回答超时，请稍后重试或切换模型"


class RpcProcess:
    """按行收发 JSON-RPC 的常驻子进程；请求与通知在同一读取顺序里分发。"""

    def __init__(
        self, args: list[str], *, line_limit: int, extra_env: dict[str, str] | None = None
    ) -> None:
        self.directory = Path(tempfile.mkdtemp(prefix="litgleaner-agent-"))
        self.line_limit = line_limit
        try:
            self.process = (
                spawn(args, self.directory, extra_env) if extra_env else spawn(args, self.directory)
            )
        except OSError:
            shutil.rmtree(self.directory, ignore_errors=True)
            raise
        self.messages: queue.Queue[bytes | None] = queue.Queue(maxsize=256)
        self.pending: deque[dict[str, Any]] = deque()
        self.overflow = threading.Event()
        self.next_id = 0
        self._close_lock = threading.Lock()
        self._closed = False
        self.workers = [
            threading.Thread(target=self._read, daemon=True),
            threading.Thread(target=self._drain_stderr, daemon=True),
        ]
        for worker in self.workers:
            worker.start()

    @property
    def alive(self) -> bool:
        return self.process.poll() is None

    def _read(self) -> None:
        assert self.process.stdout is not None
        try:
            while line := self.process.stdout.readline(self.line_limit + 1):
                if len(line) > self.line_limit:
                    self.overflow.set()
                    _kill_tree(self.process)
                    return
                try:
                    self.messages.put_nowait(line)
                except queue.Full:
                    self.overflow.set()
                    _kill_tree(self.process)
                    return
        finally:
            with suppress(queue.Full):
                self.messages.put_nowait(None)

    def _drain_stderr(self) -> None:
        assert self.process.stderr is not None
        with suppress(OSError, ValueError):
            while self.process.stderr.read(8192):
                pass

    def send(self, message: dict[str, Any]) -> None:
        assert self.process.stdin is not None
        data = (json.dumps(message, ensure_ascii=False) + "\n").encode("utf-8")
        try:
            self.process.stdin.write(data)
            self.process.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            raise TransientError(_EXITED) from None

    def notify(self, method: str) -> None:
        self.send({"method": method})

    def call(self, method: str, params: dict[str, Any], deadline: float) -> dict[str, Any]:
        self.next_id += 1
        request_id = self.next_id
        self.send({"id": request_id, "method": method, "params": params})
        skipped: list[dict[str, Any]] = []
        try:
            while True:
                message = self._receive(deadline)
                if message.get("id") == request_id and "method" not in message:
                    break
                skipped.append(message)
        finally:
            self.pending.extendleft(reversed(skipped))
        result = message.get("result")
        if "error" in message or not isinstance(result, dict):
            raise TransientError("Codex 没有返回完整回答，请确认登录状态后重试")
        return result

    def next_message(self, deadline: float) -> dict[str, Any]:
        if self.pending:
            return self.pending.popleft()
        return self._receive(deadline)

    def _receive(self, deadline: float) -> dict[str, Any]:
        while True:
            if self.overflow.is_set():
                raise PermanentError("Agent 输出超过限制，请缩小问题后重试")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TransientError(_TIMEOUT)
            try:
                line = self.messages.get(timeout=min(remaining, 0.1))
            except queue.Empty:
                continue
            if line is None:
                with suppress(queue.Full):
                    self.messages.put_nowait(None)
                raise TransientError(_EXITED)
            try:
                message = json.loads(line)
            except ValueError:
                raise TransientError("Codex 没有返回完整回答，请确认登录状态后重试") from None
            if isinstance(message, dict):
                return message
            raise TransientError("Codex 没有返回完整回答，请确认登录状态后重试")

    def close(self) -> None:
        with self._close_lock:
            if self._closed:
                return
            self._closed = True
            _kill_tree(self.process)
            with suppress(subprocess.TimeoutExpired):
                self.process.wait(timeout=5)
            for worker in self.workers:
                worker.join(timeout=5)
            for pipe in (self.process.stdin, self.process.stdout, self.process.stderr):
                if pipe is not None:
                    with suppress(OSError):
                        pipe.close()
            shutil.rmtree(self.directory, ignore_errors=True)
