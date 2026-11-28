from __future__ import annotations

import codecs
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Generator, Iterator
from contextlib import suppress
from pathlib import Path
from typing import Any

from litgleaner.domain.errors import PermanentError, TransientError


def _kill_tree(process: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=False,
        )
    else:
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(process.pid, signal.SIGKILL)


def spawn(
    args: list[str], cwd: Path, extra_env: dict[str, str] | None = None
) -> subprocess.Popen[bytes]:
    env = dict(os.environ)
    env.pop("CLAUDECODE", None)
    env.update(extra_env or {})
    kwargs: dict[str, Any] = (
        {"creationflags": 0x00000200} if sys.platform == "win32" else {"start_new_session": True}
    )
    return subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **kwargs,
    )


class ProcessIO:
    def __init__(
        self,
        args: list[str],
        *,
        cwd: Path,
        text: str | None,
        limit: int,
        active: set[subprocess.Popen[bytes]] | None,
        lock: threading.Lock | None,
        extra_env: dict[str, str] | None = None,
    ) -> None:
        self.process = spawn(args, cwd, extra_env)
        self.active, self.lock, self.limit = active, lock, limit
        self.buffers = [bytearray(), bytearray()]
        self.chunks: queue.SimpleQueue[bytes | None] = queue.SimpleQueue()
        self.overflow = threading.Event()
        if active is not None and lock is not None:
            with lock:
                active.add(self.process)
        self.workers = [
            threading.Thread(target=self.read, args=(self.process.stdout, 0), daemon=True),
            threading.Thread(target=self.read, args=(self.process.stderr, 1), daemon=True),
        ]
        for worker in self.workers:
            worker.start()
        if text is not None:
            self.send(text)

    @property
    def alive(self) -> bool:
        return self.process.poll() is None

    def send(self, text: str) -> None:
        writer = threading.Thread(target=self.write, args=(text,), daemon=True)
        self.workers.append(writer)
        writer.start()

    def read(self, pipe: Any, index: int) -> None:
        try:
            while chunk := pipe.read1(8192):
                if len(self.buffers[index]) + len(chunk) > self.limit:
                    self.overflow.set()
                    _kill_tree(self.process)
                    return
                self.buffers[index].extend(chunk)
                if index == 0:
                    self.chunks.put(chunk)
        finally:
            pipe.close()
            if index == 0:
                self.chunks.put(None)

    def write(self, text: str) -> None:
        assert self.process.stdin is not None
        try:
            self.process.stdin.write(text.encode("utf-8"))
            self.process.stdin.flush()
        except (BrokenPipeError, OSError):
            pass
        finally:
            with suppress(OSError):
                self.process.stdin.close()

    def chunks_until(self, deadline: float) -> Iterator[bytes]:
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TransientError("Agent 回答超时，请稍后重试或切换模型")
            try:
                chunk = self.chunks.get(timeout=min(remaining, 0.1))
            except queue.Empty:
                continue
            if chunk is None:
                break
            yield chunk
        try:
            self.process.wait(timeout=max(0.001, deadline - time.monotonic()))
        except subprocess.TimeoutExpired:
            raise TransientError("Agent 回答超时，请稍后重试或切换模型") from None

    def close(self) -> None:
        _kill_tree(self.process)
        self.process.wait(timeout=5)
        for worker in self.workers:
            worker.join(timeout=5)
        if self.active is not None and self.lock is not None:
            with self.lock:
                self.active.discard(self.process)

    def check(self) -> None:
        if self.overflow.is_set():
            raise PermanentError("Agent 输出超过限制，请缩小问题后重试")


def _run(
    args: list[str],
    *,
    cwd: Path,
    text: str = "",
    timeout: float = 180,
    limit: int = 2_000_000,
    active: set[subprocess.Popen[bytes]] | None = None,
    lock: threading.Lock | None = None,
) -> tuple[int, str, str]:
    process = ProcessIO(args, cwd=cwd, text=text, limit=limit, active=active, lock=lock)
    try:
        for _ in process.chunks_until(time.monotonic() + timeout):
            pass
    finally:
        process.close()
    process.check()
    return (
        process.process.returncode,
        bytes(process.buffers[0]).decode("utf-8", "replace"),
        bytes(process.buffers[1]).decode("utf-8", "replace"),
    )


def process_lines(process: ProcessIO, timeout: float) -> Generator[str]:
    decoder = codecs.getincrementaldecoder("utf-8")("replace")
    pending = ""
    try:
        for chunk in process.chunks_until(time.monotonic() + timeout):
            pending += decoder.decode(chunk)
            while "\n" in pending:
                line, pending = pending.split("\n", 1)
                yield line.rstrip("\r")
        pending += decoder.decode(b"", final=True)
        if stripped := pending.rstrip("\r"):
            yield stripped
    finally:
        process.close()
    process.check()
    if process.process.returncode != 0:
        raise PermanentError("Agent 连接失败，请在终端检查登录和模型设置后重试")
