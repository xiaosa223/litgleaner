from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SeedEntry:
    title: str
    abstract: str | None = None
    doi: str | None = None
    preprint_id: str | None = None
    venue: str | None = None
    issn: str | None = None


class SeedCollectionReader(Protocol):
    def read_collection(self, collection: str) -> tuple[SeedEntry, ...]: ...
