"""本地全文和个人记忆检索。索引是事实记录的可重建投影。"""

from dataclasses import dataclass, field
from typing import Literal, Protocol

from litgleaner.domain.document import Block
from litgleaner.ports.embedding import EmbeddingSnapshot

SearchKind = Literal[
    "paper",
    "fulltext",
    "note",
    "highlight",
    "extraction",
    "qa",
    "concept",
    "answer_card",
    "canvas",
]
Authorship = Literal["author", "user", "model"]


@dataclass(frozen=True)
class SearchHit:
    kind: SearchKind
    id: str
    paper_id: str
    title: str
    text: str
    page: int | None
    authorship: Authorship
    canvas_id: str | None = field(default=None, kw_only=True)


@dataclass(frozen=True)
class SearchCandidate(SearchHit):
    bm25: float


@dataclass(frozen=True)
class SearchSnapshot:
    candidates: tuple[SearchCandidate, ...]
    terms: tuple[str, ...]
    embeddings: EmbeddingSnapshot | None
    embedding_problem: bool = False


@dataclass(frozen=True)
class QASearchHit:
    kind: SearchKind
    id: str
    paper_id: str
    text: str
    page: int | None
    authorship: Authorship
    source_version: str
    rank: float


@dataclass(frozen=True)
class SearchDocument:
    paper_id: str
    doc_key: str


class SearchRepo(Protocol):
    def find(self, query: str, limit: int) -> tuple[SearchHit, ...]: ...
    def snapshot(self, query: str, limit: int = 512) -> SearchSnapshot: ...
    def qa_hits(
        self, query: str, paper_ids: tuple[str, ...], limit: int = 64
    ) -> tuple[QASearchHit, ...]: ...
    def pending_documents(self) -> tuple[SearchDocument, ...]: ...
    def replace_document(self, paper_id: str, doc_key: str, blocks: tuple[Block, ...]) -> None: ...
