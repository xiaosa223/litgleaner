"""发表载体的开放指标：外部目录按 ISSN 查询，本地快照按 ISSN-L 只保留最新一次（ADR 0026）。"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Protocol

from litgleaner.domain.venues import OpenVenueRecord


class VenueDirectory(Protocol):
    name: str
    batch_size: int

    def lookup(self, issns: tuple[str, ...], fetched_at: str) -> tuple[OpenVenueRecord, ...]: ...


@dataclass(frozen=True)
class SnapshotStats:
    venues: int
    latest_fetched_at: str | None


class VenueSnapshotRepo(Protocol):
    def issns_in_use(self) -> tuple[str, ...]: ...
    def fresh_issns(self, since: str) -> frozenset[str]: ...
    def save(self, records: tuple[OpenVenueRecord, ...]) -> None: ...
    def lookup(self, issns: Collection[str]) -> Mapping[str, OpenVenueRecord]: ...
    def stats(self) -> SnapshotStats: ...


class VenueStore(Protocol):
    @property
    def venues(self) -> VenueSnapshotRepo: ...
