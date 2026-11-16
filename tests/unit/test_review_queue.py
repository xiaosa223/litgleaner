from dataclasses import replace

from litgleaner.domain.mastery import MasteryPolicy, MasteryState
from litgleaner.domain.review_queue import (
    QueueEntry,
    due_queue,
    introduced_since,
    next_due_at,
)

_BASE = MasteryState(1, False, None, 0, 0, 0, "h", tracked=True)
_NOW = "2026-11-16T12:00:00+00:00"
_DAY = "2026-11-16T00:00:00+00:00"


def _entry(cid: str, due: str | None, *, reviews: int = 0, first: str | None = None) -> QueueEntry:
    return QueueEntry(cid, replace(_BASE, due_at=due, reviews=reviews, first_reviewed_at=first))


def test_overdue_longest_first_and_not_due_excluded() -> None:
    entries = (
        _entry("b", "2026-11-15T00:00:00+00:00", reviews=1),
        _entry("a", "2026-11-10T00:00:00+00:00", reviews=2),
        _entry("c", "2026-11-17T00:00:00+00:00", reviews=1),
    )
    assert due_queue(entries, now=_NOW, introduced_today=0) == ("a", "b")


def test_never_reviewed_concepts_respect_daily_limit() -> None:
    policy = MasteryPolicy(new_per_day=2)
    entries = tuple(_entry(f"n{i}", f"2026-11-1{i}T00:00:00+00:00") for i in range(5))
    old = _entry("old", "2026-11-16T00:00:00+00:00", reviews=3)
    queue = due_queue((*entries, old), now=_NOW, introduced_today=0, policy=policy)
    assert queue == ("n0", "n1", "old")
    assert due_queue(entries, now=_NOW, introduced_today=2, policy=policy) == ()


def test_dismissed_or_unplanned_entries_are_skipped() -> None:
    dismissed = QueueEntry("d", replace(_BASE, due_at=_DAY, dismissed=True, tracked=False))
    assert due_queue((dismissed,), now=_NOW, introduced_today=0) == ()


def test_introduced_since_counts_first_reviews_today() -> None:
    entries = (
        _entry("a", None, reviews=1, first="2026-11-16T08:00:00+00:00"),
        _entry("b", None, reviews=4, first="2026-11-01T08:00:00+00:00"),
        _entry("c", None),
    )
    assert introduced_since(entries, _DAY) == 1


def test_next_due_is_earliest_future_due() -> None:
    entries = (
        _entry("a", "2026-11-20T00:00:00+00:00"),
        _entry("b", "2026-11-18T00:00:00+00:00"),
        _entry("c", None),
    )
    assert next_due_at(entries) == "2026-11-18T00:00:00+00:00"
    assert next_due_at(()) is None
