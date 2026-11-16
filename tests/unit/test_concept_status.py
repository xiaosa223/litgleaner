from dataclasses import replace
from zoneinfo import ZoneInfo

from litgleaner.domain.concept_status import (
    PERSONAL_STATUSES,
    concept_status,
    week_start,
)
from litgleaner.domain.mastery import MasteryState

_STATE = MasteryState(1, False, None, 0, 0, 0, "h")


def _state(**changes: object) -> MasteryState:
    return replace(_STATE, **changes)


def test_mentioned_only_stays_in_index() -> None:
    assert concept_status(_STATE, ("mentioned",)) == "index"
    assert concept_status(_STATE, ()) == "index"


def test_core_or_prerequisite_in_read_paper_is_pending() -> None:
    assert concept_status(_STATE, ("mentioned", "core")) == "pending"
    assert concept_status(_STATE, ("prerequisite",)) == "pending"


def test_track_or_answer_means_learning() -> None:
    assert concept_status(_state(tracked=True), ("core",)) == "learning"
    assert concept_status(_state(answered=True), ()) == "learning"


def test_explain_level_means_mastered_even_when_tracked() -> None:
    assert concept_status(_state(level=2, tracked=True), ()) == "mastered"
    assert concept_status(_state(level=3), ("core",)) == "mastered"


def test_dismissed_wins_over_everything() -> None:
    state = _state(level=3, answered=True, dismissed=True)
    assert concept_status(state, ("core",)) == "dismissed"


def test_personal_statuses_are_learning_and_mastered() -> None:
    assert sorted(PERSONAL_STATUSES) == ["learning", "mastered"]


def test_week_start_uses_local_monday() -> None:
    zone = ZoneInfo("Asia/Shanghai")
    assert week_start("2026-11-15T17:00:00+00:00", zone) == "2026-11-16"
    assert week_start("2026-11-15T15:00:00+00:00", zone) == "2026-11-09"
