"""概念按精确归一化别名复用；别名与论文事实只追加，检索使用 FTS5。"""

import json
from collections.abc import Iterable
from typing import Any, cast

from sqlalchemy import Row, Select, func, literal, select, text
from sqlalchemy.dialects.sqlite import insert
from ulid import ULID

from litgleaner.domain.knowledge import (
    Concept,
    ConceptAlias,
    ConceptKind,
    ConceptOccurrence,
    ConceptRole,
    normalize_concept_name,
)
from litgleaner.domain.reading import BBox
from litgleaner.infra.db.catalog_repo import _topic_links, library_scope
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import concept, concept_alias, concept_occurrence, paper
from litgleaner.infra.db.search_repo import _WORDS, _conditions


def _concept(row: Row[Any]) -> Concept:
    return Concept(row.id, row.name, row.created_at)


def _occurrence(row: Row[Any]) -> ConceptOccurrence:
    bbox = cast(BBox, tuple(json.loads(row.bbox))) if row.bbox is not None else None
    return ConceptOccurrence(
        row.concept_id,
        row.paper_id,
        cast(ConceptRole, row.role),
        row.definition,
        row.page,
        bbox,
        bool(row.verified),
        row.input_hash,
        row.producer_version,
        row.created_at,
        cast(ConceptKind | None, row.kind),
    )


def _name_key(name: str) -> str:
    normalized = normalize_concept_name(name)
    if not normalized:
        raise ValueError("concept_name_empty")
    return normalized


def _filtered(topic_id: str | None, query: str) -> Select[Any]:
    statement = select(concept)
    if topic_id is not None:
        links = _topic_links()
        linked = select(links.c.paper_id).where(links.c.topic_id == topic_id)
        statement = statement.where(
            select(concept_occurrence.c.concept_id)
            .where(
                concept_occurrence.c.concept_id == concept.c.id,
                concept_occurrence.c.paper_id.in_(linked),
            )
            .exists()
        )
    if query.strip():
        terms = list(dict.fromkeys(_WORDS.findall(normalize_concept_name(query))))[:64]
        if not terms:
            return statement.where(literal(False))
        conditions, params, _ranked = _conditions(terms)
        statement = statement.where(
            text(
                "EXISTS (SELECT 1 FROM memory_fts AS f WHERE f.id=concept.id "
                "AND f.kind IN ('concept','concept_name') AND (" + conditions + "))"
            ).bindparams(**params)
        )
    return statement


class SqlKnowledgeRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def get(self, concept_id: str) -> Concept | None:
        return self.get_many((concept_id,)).get(concept_id)

    def library_occurrence_papers(self, concept_ids: Iterable[str]) -> dict[str, frozenset[str]]:
        grouped: dict[str, set[str]] = {}
        keys = tuple(dict.fromkeys(concept_ids))
        for start in range(0, len(keys), 500):
            rows = self._db.fetch(
                select(concept_occurrence.c.concept_id, concept_occurrence.c.paper_id)
                .join(paper, paper.c.id == concept_occurrence.c.paper_id)
                .where(
                    concept_occurrence.c.concept_id.in_(keys[start : start + 500]), library_scope()
                )
            )
            for row in rows:
                grouped.setdefault(row.concept_id, set()).add(row.paper_id)
        return {key: frozenset(value) for key, value in grouped.items()}

    def get_many(self, concept_ids: Iterable[str]) -> dict[str, Concept]:
        keys = tuple(dict.fromkeys(concept_ids))
        found: dict[str, Concept] = {}
        for start in range(0, len(keys), 500):
            chunk = keys[start : start + 500]
            for row in self._db.fetch(select(concept).where(concept.c.id.in_(chunk))):
                item = _concept(row)
                found[item.id] = item
        return found

    def resolve(self, name: str) -> Concept | None:
        normalized = normalize_concept_name(name)
        rows = self._db.fetch(
            select(concept)
            .join(
                concept_alias,
                concept_alias.c.concept_id == concept.c.id,
            )
            .where(concept_alias.c.normalized_name == normalized)
        )
        return _concept(rows[0]) if rows else None

    def register(self, name: str, language: str | None, now: str) -> Concept:
        _name_key(name)
        with self._db.atomic():
            if existing := self.resolve(name):
                return existing
            created = Concept(str(ULID()), name, now)
            self._db.write(insert(concept).values(id=created.id, name=name, created_at=now))
            self.add_alias(created.id, name, language, now)
            return created

    def add_alias(self, concept_id: str, name: str, language: str | None, now: str) -> bool:
        normalized = _name_key(name)
        with self._db.atomic():
            rows = self._db.fetch(
                select(concept_alias.c.concept_id).where(
                    concept_alias.c.normalized_name == normalized,
                )
            )
            if rows:
                if rows[0].concept_id != concept_id:
                    raise ValueError("concept_alias_conflict")
                return False
            return bool(
                self._db.write(
                    insert(concept_alias).values(
                        normalized_name=normalized,
                        concept_id=concept_id,
                        name=name,
                        language=language,
                        created_at=now,
                    )
                )
            )

    def aliases(self, concept_id: str) -> tuple[ConceptAlias, ...]:
        return self.aliases_for((concept_id,)).get(concept_id, ())

    def aliases_for(self, concept_ids: Iterable[str]) -> dict[str, tuple[ConceptAlias, ...]]:
        keys = tuple(dict.fromkeys(concept_ids))
        grouped: dict[str, list[ConceptAlias]] = {key: [] for key in keys}
        for start in range(0, len(keys), 500):
            chunk = keys[start : start + 500]
            rows = self._db.fetch(
                select(concept_alias)
                .where(concept_alias.c.concept_id.in_(chunk))
                .order_by(concept_alias.c.concept_id, concept_alias.c.normalized_name)
            )
            for row in rows:
                grouped[row.concept_id].append(
                    ConceptAlias(
                        row.normalized_name,
                        row.concept_id,
                        row.name,
                        row.language,
                        row.created_at,
                    )
                )
        return {key: tuple(items) for key, items in grouped.items()}

    def add_occurrence(self, occurrence: ConceptOccurrence) -> bool:
        return bool(
            self._db.write(
                insert(concept_occurrence)
                .values(
                    concept_id=occurrence.concept_id,
                    paper_id=occurrence.paper_id,
                    role=occurrence.role,
                    definition=occurrence.definition,
                    page=occurrence.page,
                    bbox=json.dumps(occurrence.bbox) if occurrence.bbox is not None else None,
                    verified=occurrence.verified,
                    input_hash=occurrence.input_hash,
                    producer_version=occurrence.producer_version,
                    created_at=occurrence.created_at,
                    kind=occurrence.kind,
                )
                .on_conflict_do_update(
                    index_elements=["concept_id", "paper_id"],
                    set_={"kind": occurrence.kind},
                    where=concept_occurrence.c.kind.is_(None)
                    & literal(occurrence.kind is not None),
                )
            )
        )

    def occurrences(self, concept_id: str) -> tuple[ConceptOccurrence, ...]:
        return self.occurrences_for((concept_id,)).get(concept_id, ())

    def occurrences_for(
        self, concept_ids: Iterable[str]
    ) -> dict[str, tuple[ConceptOccurrence, ...]]:
        keys = tuple(dict.fromkeys(concept_ids))
        grouped: dict[str, list[ConceptOccurrence]] = {key: [] for key in keys}
        for start in range(0, len(keys), 500):
            chunk = keys[start : start + 500]
            rows = self._db.fetch(
                select(concept_occurrence)
                .where(concept_occurrence.c.concept_id.in_(chunk))
                .order_by(
                    concept_occurrence.c.concept_id,
                    concept_occurrence.c.created_at,
                    concept_occurrence.c.paper_id,
                )
            )
            for row in rows:
                grouped[row.concept_id].append(_occurrence(row))
        return {key: tuple(items) for key, items in grouped.items()}

    def for_paper(self, paper_id: str) -> tuple[ConceptOccurrence, ...]:
        rows = self._db.fetch(
            select(concept_occurrence)
            .join(
                concept,
                concept.c.id == concept_occurrence.c.concept_id,
            )
            .where(concept_occurrence.c.paper_id == paper_id)
            .order_by(concept.c.name, concept.c.id)
        )
        return tuple(_occurrence(row) for row in rows)

    def list(
        self, topic_id: str | None, query: str, limit: int, offset: int
    ) -> tuple[Concept, ...]:
        if limit <= 0:
            return ()
        statement = _filtered(topic_id, query).order_by(concept.c.name, concept.c.id)
        return tuple(
            _concept(row)
            for row in self._db.fetch(
                statement.limit(limit).offset(max(0, offset)),
            )
        )

    def every(self) -> tuple[Concept, ...]:
        rows = self._db.fetch(select(concept).order_by(concept.c.created_at, concept.c.id))
        return tuple(_concept(row) for row in rows)

    def count(self, topic_id: str | None, query: str) -> int:
        statement = select(func.count()).select_from(_filtered(topic_id, query).subquery())
        return int(self._db.fetch(statement)[0][0])
