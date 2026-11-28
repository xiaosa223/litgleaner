from dataclasses import dataclass
from typing import Literal

MentionKind = Literal["paper_body", "annotation", "answer_card"]


@dataclass(frozen=True)
class MentionSource:
    kind: MentionKind
    id: str
    paper_id: str


@dataclass(frozen=True)
class PaperMention:
    id: str
    source: MentionSource
    target_paper_id: str
    page: int | None
    matched_term: str
    snippet: str
    created_at: str


@dataclass(frozen=True)
class PaperMentionView:
    id: str
    source_kind: MentionKind
    source_paper_id: str
    source_paper_title: str
    target_paper_id: str
    target_paper_title: str
    page: int | None
    matched_term: str
    snippet: str
    target_reading_status: str
    target_note_excerpt: str | None
