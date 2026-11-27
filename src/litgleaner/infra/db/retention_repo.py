import json
from collections import defaultdict
from collections.abc import Iterator
from contextlib import AbstractContextManager

from sqlalchemy import case, delete, select, union, update

from litgleaner.infra.db.database import Database, requested_ids
from litgleaner.infra.db.schema import (
    annotation,
    artifact,
    assessment,
    fulltext,
    inbox,
    job,
    library_entry,
    reading_state,
    score,
    sighting,
    source_capture_input,
)
from litgleaner.ports.retention import RetentionSnapshot, StoredArtifact, StoredFulltext

_UNRELATED_STAGES = frozenset({"discover", "publish", "select", "topic_draft"})


def _strings(value: object) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield key
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


class SqlRetentionRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def atomic(self) -> AbstractContextManager[None]:
        return self._db.atomic()

    def snapshot(self) -> RetentionSnapshot:
        with self._db.read_snapshot():
            records, texts = self._artifacts(), self._fulltexts()
            must_read = frozenset(
                row[0]
                for row in self._db.fetch(
                    select(assessment.c.paper_id)
                    .join(score, score.c.assessment_id == assessment.c.id)
                    .where(score.c.tier == "must_read")
                )
            )
            library = frozenset(row[0] for row in self._db.fetch(select(library_entry.c.paper_id)))
            protected = self._protected()
            preserved_keys = frozenset(
                row[0] for row in self._db.fetch(select(source_capture_input.c.blob_key).distinct())
            )
            reserved_digests = frozenset(
                row[0]
                for row in self._db.fetch(
                    select(inbox.c.pdf_sha256)
                    .where(inbox.c.pdf_sha256.is_not(None), inbox.c.status != "done")
                    .distinct()
                )
            )
            references, unscoped = self._job_references(records, texts)
            raw_papers = self._raw_papers()
        return RetentionSnapshot(
            records,
            texts,
            must_read,
            library,
            protected,
            raw_papers,
            preserved_keys,
            reserved_digests,
            references,
            unscoped,
        )

    def _artifacts(self) -> tuple[StoredArtifact, ...]:
        return tuple(
            StoredArtifact(
                row.sha256,
                row.kind,
                row.blob_key,
                row.created_at,
                row.expires_at,
                bool(row.pinned),
            )
            for row in self._db.fetch(select(artifact))
        )

    def _fulltexts(self) -> tuple[StoredFulltext, ...]:
        return tuple(
            StoredFulltext(
                row.paper_id,
                row.pdf_sha256,
                row.doc_key,
                row.source_sha256,
                row.updated_at,
            )
            for row in self._db.fetch(select(fulltext))
        )

    def _protected(self) -> frozenset[str]:
        return frozenset(
            row[0]
            for row in self._db.fetch(
                union(
                    select(reading_state.c.paper_id).where(reading_state.c.status != "abandoned"),
                    select(annotation.c.paper_id).where(annotation.c.deleted_at.is_(None)),
                )
            )
        )

    def _raw_papers(self) -> dict[str, frozenset[str]]:
        raw_papers: dict[str, set[str]] = defaultdict(set)
        for row in self._db.fetch(
            select(sighting.c.paper_id, sighting.c.raw_key).where(sighting.c.raw_key.is_not(None))
        ):
            raw_papers[row.raw_key].add(row.paper_id)
        return {key: frozenset(values) for key, values in raw_papers.items()}

    def _job_references(
        self, records: tuple[StoredArtifact, ...], texts: tuple[StoredFulltext, ...]
    ) -> tuple[frozenset[str], bool]:
        relevant = {token for item in records for token in (item.sha256, item.key)}
        relevant.update(
            token
            for row in texts
            for token in (row.paper_id, row.pdf_sha256, row.source_sha256, row.doc_key)
            if token
        )
        references: set[str] = set()
        unscoped = False
        for row in self._db.fetch(
            select(job.c.key, job.c.stage, job.c.payload).where(job.c.status != "done")
        ):
            try:
                payload = json.loads(row.payload)
            except (TypeError, ValueError):
                payload = None
            tokens = {*row.key.split(":"), *_strings(payload)}
            references.update(tokens)
            if (
                row.stage not in _UNRELATED_STAGES
                and not relevant.intersection(tokens)
                and (not isinstance(payload, dict) or not isinstance(payload.get("paper_id"), str))
            ):
                unscoped = True
        return frozenset(references), unscoped

    def detach(self, artifacts: tuple[StoredArtifact, ...], now: str) -> None:
        pdfs = tuple(item.sha256 for item in artifacts if item.kind == "pdf")
        docs = tuple(item.key for item in artifacts if item.kind == "doc")
        raw_keys = tuple(item.key for item in artifacts if item.kind == "raw")
        if raw_keys:
            self._db.write(
                update(sighting)
                .where(sighting.c.raw_key.in_(requested_ids(raw_keys)))
                .values(raw_key=None)
            )
        pdf_removed = fulltext.c.pdf_sha256.in_(requested_ids(pdfs))
        doc_removed = fulltext.c.doc_key.in_(requested_ids(docs))
        if pdfs or docs:
            pdf = case((pdf_removed, None), else_=fulltext.c.pdf_sha256)
            doc = case((doc_removed, None), else_=fulltext.c.doc_key)
            self._db.write(
                update(fulltext)
                .where(pdf_removed | doc_removed)
                .values(
                    pdf_sha256=pdf,
                    doc_key=doc,
                    status=case(
                        (doc.is_not(None), "parsed"),
                        (pdf.is_not(None) | fulltext.c.source_sha256.is_not(None), "available"),
                        else_="unavailable",
                    ),
                    quality=case((doc_removed, None), else_=fulltext.c.quality),
                )
            )
        self._db.write(
            update(artifact)
            .where(artifact.c.blob_key.in_(requested_ids(item.key for item in artifacts)))
            .values(expires_at=now)
        )

    def forget(self, item: StoredArtifact) -> None:
        self._db.write(
            delete(artifact).where(
                artifact.c.sha256 == item.sha256,
                artifact.c.kind == item.kind,
                artifact.c.blob_key == item.key,
            )
        )
