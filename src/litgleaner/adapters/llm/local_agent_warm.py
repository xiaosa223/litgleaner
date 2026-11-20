import threading
from collections.abc import Callable
from typing import Protocol


class IdleTimer:
    """空闲到期后执行一次回收；每次使用结束时重新计时。"""

    def __init__(self, seconds: float, action: Callable[[], None]) -> None:
        self._seconds = seconds
        self._action = action
        self._lock = threading.Lock()
        self._timer: threading.Timer | None = None

    def arm(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
            self._timer = threading.Timer(self._seconds, self._action)
            self._timer.daemon = True
            self._timer.start()

    def cancel(self) -> None:
        with self._lock:
            if self._timer is not None:
                self._timer.cancel()
                self._timer = None


class Warm(Protocol):
    def recycle(self) -> None: ...
    def close(self) -> None: ...


class WarmRegistry:
    """登记持有预热进程的组件：新配置的客户端出现时回收旧进程，常驻服务退出时全部关闭。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._members: list[Warm] = []

    def track(self, member: Warm) -> None:
        with self._lock:
            if all(item is not member for item in self._members):
                self._members.append(member)

    def untrack(self, member: Warm) -> None:
        with self._lock:
            self._members = [item for item in self._members if item is not member]

    def recycle_all(self) -> None:
        with self._lock:
            members = list(self._members)
        for member in members:
            member.recycle()

    def close_all(self) -> None:
        with self._lock:
            members = list(self._members)
        for member in members:
            member.close()


WARM = WarmRegistry()
