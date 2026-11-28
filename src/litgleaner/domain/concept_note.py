from dataclasses import dataclass

MAX_NOTE_LENGTH = 4000


@dataclass(frozen=True)
class ConceptNoteView:
    concept_id: str
    body: str
    revision: int
    updated_at: str | None
