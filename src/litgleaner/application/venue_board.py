"""进程内的载体同步状态：同一时间只跑一次同步，记住最近一次的结果。"""

import threading
from dataclasses import dataclass


@dataclass(frozen=True)
class VenueSyncSummary:
    started_at: str
    finished_at: str
    requested: int
    skipped: int
    updated: int
    failed: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()


class VenueSyncBoard:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running = False
        self._last: VenueSyncSummary | None = None

    def begin(self) -> bool:
        with self._lock:
            if self._running:
                return False
            self._running = True
            return True

    def finish(self, summary: VenueSyncSummary | None) -> None:
        with self._lock:
            self._running = False
            if summary is not None:
                self._last = summary

    @property
    def running(self) -> bool:
        return self._running

    @property
    def last(self) -> VenueSyncSummary | None:
        return self._last
