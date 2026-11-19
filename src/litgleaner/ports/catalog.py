"""文库查询：只有用户接触过的论文进入文库，不依赖最近推荐的窗口。"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Literal, Protocol

from litgleaner.domain.reading import ReadingStatus

LibraryStatus = Literal["new", "queued", "reading", "read", "abandoned"]
StatusFilter = Literal["all", "new", "queued", "reading", "read", "abandoned"]


@dataclass(frozen=True)
class CatalogQuery:
    status: StatusFilter = "all"
    topic_id: str | None = None
    q: str = ""
    limit: int = 50
    offset: int = 0


@dataclass(frozen=True)
class CatalogEntry:
    paper_id: str
    topic_ids: tuple[str, ...]
    card: Mapping[str, Any] | None = None
    card_topic_id: str | None = None
    pushed_at: str | None = None


@dataclass(frozen=True)
class CatalogResult:
    entries: tuple[CatalogEntry, ...]
    total: int
    counts: Mapping[str, int]


@dataclass(frozen=True)
class RecommendationScope:
    topic_id: str
    topic_hash: str
    semantic_hash: str
    policy_hash: str
    tiers: tuple[str, ...]


@dataclass(frozen=True)
class Recommendation:
    paper_id: str
    topic_id: str
    pushed_at: str | None
    assessment_id: int | None
    score: int | None
    tier: str | None
    provisional: bool
    status: ReadingStatus | None


class CatalogRepo(Protocol):
    def recommendations(
        self, scopes: tuple[RecommendationScope, ...], topic_id: str | None
    ) -> tuple[Recommendation, ...]: ...

    def page(self, query: CatalogQuery) -> CatalogResult: ...
