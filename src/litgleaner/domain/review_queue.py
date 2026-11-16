from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from litgleaner.domain.mastery import DEFAULT_POLICY, MasteryPolicy, MasteryState, is_due


@dataclass(frozen=True)
class QueueEntry:
    concept_id: str
    state: MasteryState


def _at(value: str) -> datetime:
    return datetime.fromisoformat(value)


def introduced_since(entries: Iterable[QueueEntry], day_start: str) -> int:
    start = _at(day_start)
    return sum(
        1
        for entry in entries
        if entry.state.first_reviewed_at is not None and _at(entry.state.first_reviewed_at) >= start
    )


def due_queue(
    entries: Iterable[QueueEntry],
    *,
    now: str,
    introduced_today: int,
    policy: MasteryPolicy = DEFAULT_POLICY,
) -> tuple[str, ...]:
    due = sorted(
        (e for e in entries if e.state.in_plan and is_due(e.state, now)),
        key=lambda e: (_at(e.state.due_at or now), e.concept_id),
    )
    allowance = max(0, policy.new_per_day - introduced_today)
    queue: list[str] = []
    for entry in due:
        if entry.state.reviews == 0:
            if allowance <= 0:
                continue
            allowance -= 1
        queue.append(entry.concept_id)
    return tuple(queue)


def next_due_at(entries: Iterable[QueueEntry]) -> str | None:
    planned = [e.state.due_at for e in entries if e.state.in_plan and e.state.due_at]
    return min(planned, key=_at) if planned else None
