from dataclasses import dataclass
from typing import Protocol

from litgleaner.domain.principle import PrincipleResult
from litgleaner.ports.library import ReferenceLibrary


@dataclass(frozen=True)
class LibrarySettingsView:
    configured: bool
    enabled: bool
    running: bool
    authorized: bool
    collection: str
    attach_pdf: bool
    detail: str | None = None


class LocalSettings(Protocol):
    def principle_enabled(self) -> bool: ...
    def save_principle(self, enabled: bool) -> bool: ...
    def library_view(self) -> LibrarySettingsView: ...
    def save_library(self, enabled: bool, collection: str | None) -> LibrarySettingsView: ...
    def authorize_library(self) -> LibrarySettingsView: ...
    def manages_library(self) -> bool: ...
    def current_library(self) -> ReferenceLibrary | None: ...


class PrincipleRepo(Protocol):
    def get(self, paper_id: str, fingerprint: str, mode: str) -> PrincipleResult | None: ...
    def latest(self, paper_id: str) -> PrincipleResult | None: ...
    def add(
        self, paper_id: str, fingerprint: str, result: PrincipleResult, language: str, now: str
    ) -> PrincipleResult: ...
