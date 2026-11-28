from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from litgleaner.domain.knowledge import ConceptRole
from litgleaner.domain.mastery import EXPLAIN, MasteryState

ConceptStatus = Literal["index", "pending", "learning", "mastered", "dismissed"]
PERSONAL_STATUSES: frozenset[ConceptStatus] = frozenset({"learning", "mastered"})
PENDING_ROLES: frozenset[ConceptRole] = frozenset({"core", "prerequisite"})
READ_STATUSES: tuple[str, ...] = ("reading", "read")


@dataclass(frozen=True)
class ReadOccurrence:
    concept_id: str
    paper_id: str
    role: ConceptRole
    read_at: str
    paper_status: str = "read"
    has_verified_def: bool = True
    annotated_on_page: bool = False


def pending_signal(occurrences: Iterable[ReadOccurrence]) -> bool:
    papers: set[str] = set()
    for item in occurrences:
        if item.paper_status not in READ_STATUSES:
            continue
        if item.annotated_on_page or (
            item.paper_status == "read" and item.role == "core" and item.has_verified_def
        ):
            return True
        if item.role in PENDING_ROLES:
            papers.add(item.paper_id)
    return len(papers) >= 2


def _status(state: MasteryState, pending: bool) -> ConceptStatus:
    if state.dismissed:
        return "dismissed"
    if state.level >= EXPLAIN:
        return "mastered"
    if state.tracked or state.answered:
        return "learning"
    return "pending" if pending else "index"


def concept_status(
    state: MasteryState, read_roles: Iterable[ConceptRole], *, pending_eligible: bool = True
) -> ConceptStatus:
    return _status(state, pending_eligible and any(role in PENDING_ROLES for role in read_roles))


def read_concept_status(
    state: MasteryState, occurrences: Iterable[ReadOccurrence], *, pending_eligible: bool = True
) -> ConceptStatus:
    return _status(state, pending_eligible and pending_signal(occurrences))


def week_start(at: str, zone: ZoneInfo) -> str:
    local = datetime.fromisoformat(at).astimezone(zone).date()
    return (local - timedelta(days=local.weekday())).isoformat()
