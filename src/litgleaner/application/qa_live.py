from collections import OrderedDict, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from threading import Condition, Lock
from typing import Literal

EventKind = Literal["phase", "draft", "final", "error", "not_live"]
MAX_SUBSCRIPTIONS = 32
TERMINAL = {"final", "error", "not_live"}


@dataclass(frozen=True)
class LiveEvent:
    kind: EventKind
    data: str


@dataclass
class _Question:
    running: bool = False
    subscribers: set["LiveSubscription"] = field(default_factory=set)
    latest: OrderedDict[EventKind, LiveEvent] = field(default_factory=OrderedDict)


class LiveSubscription:
    def __init__(self, live: "QALive", question_id: str) -> None:
        self._live = live
        self._question_id = question_id
        self._events: deque[LiveEvent] = deque(maxlen=live.buffer_size)
        self._done = False
        self._closed = False
        self._wakeup: Callable[[], None] | None = None

    def set_wakeup(self, wakeup: Callable[[], None] | None) -> None:
        with self._live._condition:
            self._wakeup = wakeup
        if wakeup is not None:
            wakeup()

    @property
    def closed(self) -> bool:
        with self._live._condition:
            return self._closed or (self._done and not self._events)

    def get(self, timeout: float = 0.5) -> LiveEvent | None:
        with self._live._condition:
            self._live._condition.wait_for(
                lambda: self._events or self._done or self._closed, timeout
            )
            if self._closed or not self._events:
                return None
            event = self._events.popleft()
            if event.kind in TERMINAL or (self._done and not self._events):
                self._close()
            return event

    def close(self) -> None:
        with self._live._condition:
            self._close()
            self._live._condition.notify_all()
            wakeup = self._wakeup
        if wakeup is not None:
            wakeup()

    def _close(self) -> None:
        self._closed = True
        self._live._subscriptions.discard(self)
        self._events.clear()
        if question := self._live._questions.get(self._question_id):
            question.subscribers.discard(self)

    def __enter__(self) -> "LiveSubscription":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


class QALive:
    def __init__(
        self, buffer_size: int = 16, max_questions: int = 128, max_subscribers: int = 64
    ) -> None:
        if buffer_size < 2 or max_questions < 1 or max_subscribers < 1:
            raise ValueError("实时通道容量必须为正，事件缓冲至少为 2")
        self.buffer_size = buffer_size
        self._max_questions = max_questions
        self._max_subscribers = max_subscribers
        self._condition = Condition(Lock())
        self._questions: OrderedDict[str, _Question] = OrderedDict()
        self._subscriptions: set[LiveSubscription] = set()

    def start(self, question_id: str, *, running: bool = False) -> None:
        wakeups: list[Callable[[], None]] = []
        with self._condition:
            if question_id in self._questions:
                self._questions[question_id].running |= running
                return
            while len(self._questions) >= self._max_questions:
                candidates = [key for key, item in self._questions.items() if not item.running]
                if not candidates:
                    break
                victim = next(
                    (key for key in candidates if not self._questions[key].subscribers),
                    candidates[0],
                )
                oldest = self._questions.pop(victim)
                for subscriber in oldest.subscribers:
                    subscriber._events.clear()
                    subscriber._events.append(LiveEvent("not_live", "不在本进程执行"))
                    subscriber._done = True
                    if subscriber._wakeup is not None:
                        wakeups.append(subscriber._wakeup)
            self._questions[question_id] = _Question(running=running)
            self._condition.notify_all()
        for wakeup in wakeups:
            wakeup()

    def mark_running(self, question_id: str) -> None:
        self.start(question_id, running=True)

    def publish(self, question_id: str, kind: EventKind, data: str) -> None:
        with self._condition:
            question = self._questions.get(question_id)
            if question is None or any(key in TERMINAL for key in question.latest):
                return
            event = LiveEvent(kind, data)
            question.latest[kind] = event
            question.latest.move_to_end(kind)
            for subscriber in question.subscribers:
                subscriber._events.append(event)
            self._condition.notify_all()
            wakeups = [s._wakeup for s in question.subscribers if s._wakeup is not None]
        for wakeup in wakeups:
            wakeup()

    def finish(self, question_id: str) -> None:
        wakeups: list[Callable[[], None]] = []
        with self._condition:
            if question := self._questions.pop(question_id, None):
                for subscriber in question.subscribers:
                    subscriber._done = True
                    if not subscriber._events:
                        self._subscriptions.discard(subscriber)
                    if subscriber._wakeup is not None:
                        wakeups.append(subscriber._wakeup)
            self._condition.notify_all()
        for wakeup in wakeups:
            wakeup()

    def subscribe(self, question_id: str, *, enabled: bool = True) -> LiveSubscription:
        with self._condition:
            subscriber = LiveSubscription(self, question_id)
            question = self._questions.get(question_id)
            if (
                not enabled
                or question is None
                or len(question.subscribers) >= self._max_subscribers
                or len(self._subscriptions) >= MAX_SUBSCRIPTIONS
            ):
                subscriber._events.append(LiveEvent("not_live", "不在本进程执行"))
                subscriber._done = True
            else:
                subscriber._events.extend(question.latest.values())
                question.subscribers.add(subscriber)
                self._subscriptions.add(subscriber)
            return subscriber

    def subscriber_count(self, question_id: str) -> int:
        with self._condition:
            question = self._questions.get(question_id)
            return len(question.subscribers) if question else 0
