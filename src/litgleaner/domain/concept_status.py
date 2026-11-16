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


def concept_status(state: MasteryState, read_roles: Iterable[ConceptRole]) -> ConceptStatus:
    if state.dismissed:
        return "dismissed"
    if state.level >= EXPLAIN:
        return "mastered"
    if state.tracked or state.answered:
        return "learning"
    if any(role in PENDING_ROLES for role in read_roles):
        return "pending"
    return "index"


def week_start(at: str, zone: ZoneInfo) -> str:
    local = datetime.fromisoformat(at).astimezone(zone).date()
    return (local - timedelta(days=local.weekday())).isoformat()
