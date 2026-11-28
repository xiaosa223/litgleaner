import json
import queue
import threading
import time
from collections import deque
from contextlib import suppress
from pathlib import Path
from typing import Any

from litgleaner.adapters.llm.local_agent_process import ProcessIO
from litgleaner.domain.errors import PermanentError, TransientError


class AcpTransport:
    def __init__(
        self, args: list[str], cwd: Path, env: dict[str, str], timeout: float, limit: int
    ) -> None:
        self.io = ProcessIO(
            args, cwd=cwd, text=None, limit=limit, active=None, lock=None, extra_env=env
        )
        self.deadline = time.monotonic() + timeout
        self.pending = b""
        self.lines: deque[bytes] = deque()
        self.sequence = 0
        self.session: str | None = None
        self.text: list[str] = []
        self.usage: dict[str, Any] = {}
        self._close_lock = threading.Lock()
        self._closed = False

    def send(self, message: dict[str, Any], *, wait: bool = True) -> None:
        payload = (json.dumps({"jsonrpc": "2.0", **message}) + "\n").encode()
        finished = threading.Event()
        errors: list[Exception] = []

        def write() -> None:
            try:
                assert self.io.process.stdin is not None
                self.io.process.stdin.write(payload)
                self.io.process.stdin.flush()
            except (OSError, ValueError) as error:
                errors.append(error)
            finally:
                finished.set()

        worker = threading.Thread(target=write, daemon=True)
        self.io.workers.append(worker)
        worker.start()
        if not wait:
            return
        if not finished.wait(max(0, self.deadline - time.monotonic())):
            raise TransientError("ACP 请求超时")
        if errors:
            raise TransientError("ACP 连接已关闭")

    def receive(self) -> dict[str, Any]:
        while True:
            self.io.check()
            if time.monotonic() >= self.deadline:
                raise TransientError("ACP 回答超时")
            if self.lines:
                raw = self.lines.popleft()
                try:
                    message = json.loads(raw)
                except (ValueError, UnicodeError, RecursionError):
                    continue
                if isinstance(message, dict) and message.get("jsonrpc") == "2.0":
                    return message
                continue
            try:
                remaining = max(0.001, min(0.1, self.deadline - time.monotonic()))
                chunk = self.io.chunks.get(timeout=remaining)
            except queue.Empty:
                continue
            if chunk is None:
                raise TransientError("ACP 意外结束，未返回完整回答")
            pieces = (self.pending + chunk).split(b"\n")
            self.pending = pieces.pop()
            self.lines.extend(pieces)

    def request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        self.sequence += 1
        request_id = self.sequence
        self.send({"id": request_id, "method": method, "params": params})
        while True:
            message = self.receive()
            self.handle(message)
            if message.get("id") == request_id and "method" not in message:
                if "error" in message:
                    raise PermanentError("ACP 请求被拒绝")
                result = message.get("result")
                if not isinstance(result, dict):
                    raise TransientError("ACP 响应格式无效")
                return result

    def handle(self, message: dict[str, Any]) -> None:
        method = message.get("method")
        params = message.get("params", {})
        if method == "session/request_permission":
            self.send({"id": message.get("id"), "result": {"outcome": {"outcome": "cancelled"}}})
        elif method == "session/update" and isinstance(params, dict):
            update = params.get("update", {})
            if isinstance(update, dict):
                self.update(update)
        elif method is not None and "id" in message:
            self.send({"id": message["id"], "error": {"code": -32601, "message": "Unsupported"}})

    def update(self, update: dict[str, Any]) -> None:
        kind = update.get("sessionUpdate")
        if not isinstance(kind, str):
            return
        if kind in {"tool_call", "tool_call_update"}:
            self.text.clear()
            with suppress(TransientError, OSError):
                self.send(
                    {"method": "session/cancel", "params": {"sessionId": self.session}}, wait=False
                )
            self.close()
            raise PermanentError("local_agent_tool_call_blocked")
        if kind == "agent_message_chunk":
            content = update.get("content", {})
            if isinstance(content, dict) and content.get("type") == "text":
                text = content.get("text")
                if isinstance(text, str):
                    self.text.append(text)
        if kind == "usage_update":
            self.usage.update(update)

    def turn(self, directory: Path, prompt: str) -> dict[str, Any]:
        self.request(
            "initialize",
            {
                "protocolVersion": 1,
                "clientCapabilities": {
                    "fs": {"readTextFile": False, "writeTextFile": False},
                    "terminal": False,
                },
            },
        )
        session = self.request("session/new", {"cwd": str(directory), "mcpServers": []})
        self.session = session.get("sessionId")
        if not isinstance(self.session, str) or not self.session:
            raise TransientError("ACP 未创建会话")
        modes = session.get("modes", {})
        available = modes.get("availableModes", []) if isinstance(modes, dict) else []
        if not isinstance(available, list):
            raise TransientError("ACP 会话模式格式无效")
        ids = [mode.get("id") for mode in available if isinstance(mode, dict)]
        selected = next((mode for mode in ("read-only", "plan") if mode in ids), None)
        if selected:
            self.request("session/set_mode", {"sessionId": self.session, "modeId": selected})
        result = self.request(
            "session/prompt",
            {"sessionId": self.session, "prompt": [{"type": "text", "text": prompt}]},
        )
        if result.get("stopReason") != "end_turn":
            self.text.clear()
            raise TransientError("ACP 未完整结束回答")
        return result

    def close(self) -> None:
        with self._close_lock:
            if self._closed:
                return
            self._closed = True
            self.io.close()
            if self.io.process.stdin is not None:
                with suppress(OSError):
                    self.io.process.stdin.close()
