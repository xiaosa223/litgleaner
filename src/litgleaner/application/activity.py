from collections import OrderedDict
from contextvars import ContextVar
from dataclasses import dataclass, replace
from threading import Lock

MAX_ACTIVITIES = 512
current_job_key: ContextVar[str | None] = ContextVar("current_job_key", default=None)


@dataclass(frozen=True)
class Activity:
    key: str
    paper_id: str
    stage: str
    since: str
    provider: str | None = None


class ActivityBoard:
    def __init__(self) -> None:
        self._lock = Lock()
        self._items: OrderedDict[str, Activity] = OrderedDict()

    def register(
        self, key: str, paper_id: str, stage: str, since: str, provider: str | None = None
    ) -> None:
        with self._lock:
            self._items[key] = Activity(key, paper_id, stage, since, provider)
            self._items.move_to_end(key)
            while len(self._items) > MAX_ACTIVITIES:
                self._items.popitem(last=False)

    def set_provider(self, key: str, provider: str) -> None:
        with self._lock:
            if current := self._items.get(key):
                self._items[key] = replace(current, provider=provider)
                self._items.move_to_end(key)

    def clear(self, key: str) -> None:
        with self._lock:
            self._items.pop(key, None)

    def snapshot(self) -> tuple[Activity, ...]:
        with self._lock:
            return tuple(self._items.values())
