from contextlib import AbstractContextManager
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class StoredArtifact:
    sha256: str
    kind: str
    key: str
    created_at: str
    expires_at: str | None
    pinned: bool


@dataclass(frozen=True)
class StoredFulltext:
    paper_id: str
    pdf_sha256: str | None
    doc_key: str | None
    source_sha256: str | None
    updated_at: str


@dataclass(frozen=True)
class RetentionSnapshot:
    artifacts: tuple[StoredArtifact, ...]
    fulltexts: tuple[StoredFulltext, ...]
    must_read: frozenset[str]
    library_entries: frozenset[str]
    protected_papers: frozenset[str]
    raw_papers: dict[str, frozenset[str]]
    protected_keys: frozenset[str]
    protected_digests: frozenset[str]
    job_references: frozenset[str]
    unscoped_jobs: bool


class RetentionStore(Protocol):
    def atomic(self) -> AbstractContextManager[None]: ...
    def snapshot(self) -> RetentionSnapshot: ...
    def detach(self, artifacts: tuple[StoredArtifact, ...], now: str) -> None: ...
    def forget(self, item: StoredArtifact) -> None: ...


class RetentionFiles(Protocol):
    def raw_artifacts(self) -> tuple[StoredArtifact, ...]: ...
    def size(self, key: str) -> int: ...
    def delete(self, key: str) -> None: ...
