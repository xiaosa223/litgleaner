from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from litgleaner.domain.language import UILanguageCode


@dataclass(frozen=True)
class LanguageSettingsView:
    ui: UILanguageCode
    reading: str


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
    runtime_installed: bool = True
    bundled: bool = False


@dataclass(frozen=True)
class ReembedSummary:
    created: int
    reused: int
    skipped: int


@dataclass(frozen=True)
class AutostartSettingsView:
    enabled: bool
    supported: bool
    platform: str
    reason: str | None = None


class SystemSettings(Protocol):
    def autostart_view(self) -> AutostartSettingsView: ...

    def save_autostart(self, enabled: bool) -> AutostartSettingsView: ...

    def language_view(self) -> LanguageSettingsView: ...

    def save_language(self, ui: str, reading: str) -> LanguageSettingsView: ...

    def sources_view(self) -> SourceSettingsView: ...

    def save_sources(self, enabled: Mapping[str, bool]) -> SourceSettingsView: ...

    def embeddings_view(self) -> EmbeddingSettingsView: ...

    def run_reembed(self) -> ReembedSummary: ...
