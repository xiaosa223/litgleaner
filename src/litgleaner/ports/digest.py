from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class DigestRecord:
    id: str
    route_id: str
    topic_id: str
    channel: str
    period: str


@dataclass(frozen=True)
class RecentPush:
    digest_id: str
    topic_id: str
    period: str
    created_at: str
    paper_id: str
    card: Mapping[str, Any]
