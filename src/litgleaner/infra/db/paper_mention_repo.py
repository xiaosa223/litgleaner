from collections.abc import Iterable
from typing import cast

from sqlalchemy import delete, func, insert, or_, select

from litgleaner.domain.memory import MemoryPaper
from litgleaner.domain.paper_mention import MentionKind, MentionSource, PaperMention
from litgleaner.domain.reading import Annotation
from litgleaner.infra.db.catalog_repo import library_scope
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.reader_repo import _to_annotation
from litgleaner.infra.db.schema import (
    annotation,
    concept,
    concept_occurrence,
    paper,
    paper_mention,
    reading_state,
)


class SqlPaperMentionRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def library(self, paper_ids: Iterable[str] | None = None) -> dict[str, MemoryPaper]:
        statement = (
            select(
                paper.c.id,
                paper.c.title,
                func.coalesce(reading_state.c.status, "new").label("reading_status"),
            )
            .outerjoin(reading_state, reading_state.c.paper_id == paper.c.id)
            .where(library_scope())
            .order_by(paper.c.id)
        )
        if paper_ids is not None:
            statement = statement.where(paper.c.id.in_(tuple(paper_ids)))
        return {
            row.id: MemoryPaper(row.id, row.title, row.reading_status)
            for row in self._db.fetch(statement)
        }

    def replace(self, source: MentionSource, rows: tuple[PaperMention, ...]) -> None:
        with self._db.atomic():
            self._db.write(
                delete(paper_mention).where(
                    paper_mention.c.source_kind == source.kind,
                    paper_mention.c.source_id == source.id,
                    paper_mention.c.source_paper_id == source.paper_id,
                )
            )
            if rows:
                self._db.write(
                    insert(paper_mention).values(
                        [
                            {
                                "id": row.id,
                                "source_kind": source.kind,
                                "source_id": source.id,
                                "source_paper_id": source.paper_id,
                                "page": row.page,
                                "target_paper_id": row.target_paper_id,
                                "matched_term": row.matched_term,
                                "snippet": row.snippet,
                                "created_at": row.created_at,
                            }
                            for row in rows
                        ]
                    )
                )

    def method_names(self) -> dict[str, tuple[str, ...]]:
        rows = self._db.fetch(
            select(concept_occurrence.c.paper_id, concept.c.name)
            .join(concept, concept.c.id == concept_occurrence.c.concept_id)
            .join(paper, paper.c.id == concept_occurrence.c.paper_id)
            .where(
                library_scope(),
                concept_occurrence.c.role == "core",
                or_(
                    concept_occurrence.c.kind.in_(("method", "tool")),
                    concept_occurrence.c.kind.is_(None),
                ),
            )
            .order_by(concept_occurrence.c.paper_id, concept.c.name)
        )
        result: dict[str, list[str]] = {}
        for row in rows:
            result.setdefault(row.paper_id, []).append(row.name)
        return {key: tuple(value) for key, value in result.items()}

    def annotations(self, paper_ids: Iterable[str]) -> tuple[Annotation, ...]:
        rows = self._db.fetch(
            select(annotation)
            .where(annotation.c.paper_id.in_(tuple(paper_ids)), annotation.c.deleted_at.is_(None))
            .order_by(annotation.c.updated_at, annotation.c.id)
        )
        return tuple(_to_annotation(row) for row in rows)

    def for_paper(self, paper_id: str, limit: int) -> tuple[PaperMention, ...]:
        library = select(paper.c.id).where(library_scope())
        rows = self._db.fetch(
            select(paper_mention)
            .where(
                or_(
                    paper_mention.c.source_paper_id == paper_id,
                    paper_mention.c.target_paper_id == paper_id,
                ),
                paper_mention.c.source_paper_id.in_(library),
                paper_mention.c.target_paper_id.in_(library),
            )
            .order_by(paper_mention.c.created_at.desc(), paper_mention.c.id)
            .limit(limit)
        )
        return tuple(
            PaperMention(
                row.id,
                MentionSource(
                    cast(MentionKind, row.source_kind), row.source_id, row.source_paper_id
                ),
                row.target_paper_id,
                row.page,
                row.matched_term,
                row.snippet,
                row.created_at,
            )
            for row in rows
        )
