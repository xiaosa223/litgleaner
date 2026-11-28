from sqlalchemy import select

from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import artifact, fulltext, library_entry


class SqlLibrarySyncRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def translated_pdf_key(self, paper_id: str) -> str | None:
        states = self._db.fetch(
            select(fulltext.c.pdf_sha256).where(fulltext.c.paper_id == paper_id)
        )
        if not states or not states[0].pdf_sha256:
            return None
        suffix = f"/{states[0].pdf_sha256}."
        rows = self._db.fetch(
            select(artifact.c.blob_key)
            .where(
                artifact.c.kind == "translated_pdf",
                artifact.c.blob_key.contains(suffix, autoescape=True),
            )
            .order_by(artifact.c.created_at.desc(), artifact.c.sha256.desc())
            .limit(1)
        )
        return str(rows[0].blob_key) if rows else None

    def saved_papers(self, library: str) -> tuple[str, ...]:
        rows = self._db.fetch(
            select(library_entry.c.paper_id).where(library_entry.c.library == library)
        )
        return tuple(row.paper_id for row in rows)
