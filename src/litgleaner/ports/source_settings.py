from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class SourceItemView:
    name: str
    adapter: str
    enabled: bool
    active: bool
    missing_credentials: tuple[str, ...]
    can_enable: bool = True
    reason: str | None = None


@dataclass(frozen=True)
class SourceSettingsView:
    sources: tuple[SourceItemView, ...]
    contact_email_set: bool


@dataclass(frozen=True)
class EmbeddingSettingsView:
    enabled: bool
    model: str | None
    dimensions: int | None
    available: bool
    total_papers: int
    cached: int
    pending: int
    reason: str | None = None


@dataclass(frozen=True)
class ReembedSummary:
    created: int
    reused: int
    skipped: int


class SystemSettings(Protocol):
    def sources_view(self) -> SourceSettingsView: ...

    def save_sources(self, enabled: Mapping[str, bool]) -> SourceSettingsView: ...

    def embeddings_view(self) -> EmbeddingSettingsView: ...

    def run_reembed(self) -> ReembedSummary: ...
