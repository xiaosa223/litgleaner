import json
from collections.abc import Mapping
from typing import Any

from sqlalchemy import select

from litgleaner.domain.library import reference_aliases
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import (
    digest,
    digest_item,
    miss_log,
    paper,
    paper_alias,
    sighting,
    survey_work,
    triage,
)


class SqlAuditRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def recommended(self, topic_id: str) -> tuple[str, ...]:
        rows = self._db.fetch(
            select(digest_item.c.paper_id)
            .join(digest, digest.c.id == digest_item.c.digest_id)
            .where(digest.c.topic_id == topic_id)
            .distinct()
        )
        return tuple(row.paper_id for row in rows)

    def cohort(self, topic_id: str, topic_hash: str) -> tuple[str, ...]:
        rows = self._db.fetch(
            select(triage.c.paper_id).where(
                triage.c.topic_id == topic_id, triage.c.topic_hash == topic_hash
            )
        )
        found = {row.paper_id for row in rows}
        works = self._db.fetch(
            select(survey_work.c.data).where(
                survey_work.c.topic_id == topic_id, survey_work.c.topic_hash == topic_hash
            )
        )
        found.update(pid for work in works for pid in json.loads(work.data).get("paper_ids", []))
        return tuple(sorted(found))

    def discovered(self, query_hashes: tuple[str, ...]) -> tuple[str, ...]:
        rows = self._db.fetch(
            select(sighting.c.paper_id).where(sighting.c.query_hash.in_(query_hashes)).distinct()
        )
        return tuple(row.paper_id for row in rows)

    def surveyed(self, topic_id: str) -> int:
        rows = self._db.fetch(select(survey_work.c.data).where(survey_work.c.topic_id == topic_id))
        return len({pid for row in rows for pid in json.loads(row.data).get("paper_ids", [])})

    def resolve(self, identifier: str) -> tuple[str, ...]:
        aliases = reference_aliases(identifier)
        if aliases:
            found = {
                row.paper_id
                for alias in aliases
                for row in self._db.fetch(
                    select(paper_alias.c.paper_id).where(
                        paper_alias.c.scheme == alias.scheme, paper_alias.c.value == alias.value
                    )
                )
            }
            return tuple(sorted(found))
        exact = self._db.fetch(select(paper.c.id).where(paper.c.id == identifier))
        if exact:
            return tuple(row.id for row in exact)
        rows = self._db.fetch(
            select(paper.c.id).where(paper.c.title.icontains(identifier, autoescape=True)).limit(2)
        )
        return tuple(row.id for row in rows)

    def add_miss(self, record: Mapping[str, Any]) -> None:
        self._db.write(miss_log.insert().values(**record))

    def miss_logs(self, topic_id: str, limit: int = 50) -> list[dict[str, Any]]:
        rows = self._db.fetch(
            select(miss_log)
            .where(miss_log.c.topic_id == topic_id)
            .order_by(miss_log.c.created_at.desc(), miss_log.c.id.desc())
            .limit(limit)
        )
        return [dict(row._mapping) for row in rows]
