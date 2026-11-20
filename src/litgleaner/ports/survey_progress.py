"""调研进度的有界事实投影。"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from litgleaner.domain.identity import Alias


@dataclass(frozen=True)
class PaperFact:
    paper_id: str
    title: str
    abstract: str | None
    changed_at: str
    relevant: bool | None
    reason: str | None
    fulltext_status: str | None
    pdf_sha256: str | None
    provider: str | None
    score: float | None
    cites_anchor: bool
    assessment_id: int | None
    extraction_exists: bool
    venue: str | None = None
    issn: str | None = None
    publication_types: tuple[str, ...] = ()
    aliases: tuple[Alias, ...] = ()


@dataclass(frozen=True)
class ProgressJob:
    key: str
    payload: Mapping[str, Any]
    status: str
    last_error: str | None
    first_deferred_at: str | None
    updated_at: str
    next_run_at: str
    wait_source: str | None = None
