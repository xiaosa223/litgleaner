from typing import Protocol, runtime_checkable


@runtime_checkable
class SyncReadStates(Protocol):
    def read_identifiers(self) -> tuple[str, ...]: ...


class LibrarySyncRepo(Protocol):
    def translated_pdf_key(self, paper_id: str) -> str | None: ...
    def saved_papers(self, library: str) -> tuple[str, ...]: ...
