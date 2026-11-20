"""开放载体快照：同步范围、按 ISSN-L 覆盖保存、单条语句批量查找。"""

import json
from collections.abc import Collection, Mapping
from typing import Any

from sqlalchemy import Row, delete, exists, func, or_, select, text
from sqlalchemy.dialects.sqlite import insert

from litgleaner.domain.venues import OpenVenueRecord
from litgleaner.infra.db.catalog_repo import library_scope
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import assessment, digest_item, paper, score, venue_snapshot
from litgleaner.ports.venues import SnapshotStats

_LOOKUP = text(
    "SELECT matched.value AS matched_issn, v.* FROM venue_snapshot v "
    "JOIN json_each(v.issns) matched "
    "WHERE matched.value IN (SELECT value FROM json_each(:issns))"
)
_FIELDS = (
    "display_name",
    "publisher",
    "is_in_doaj",
    "is_core",
    "h_index",
    "two_year_mean_citedness",
    "source",
    "fetched_at",
)


def _record(row: Row[Any]) -> OpenVenueRecord:
    values = row._mapping
    return OpenVenueRecord(
        issn_l=values["issn_l"],
        issns=tuple(json.loads(values["issns"])),
        **{name: values[name] for name in _FIELDS},
    )


def _recommended() -> Any:
    scored = (
        select(assessment.c.paper_id)
        .join(score, score.c.assessment_id == assessment.c.id)
        .where(assessment.c.paper_id == paper.c.id)
    )
    pushed = select(digest_item.c.paper_id).where(digest_item.c.paper_id == paper.c.id)
    return or_(exists(scored.correlate(paper)), exists(pushed.correlate(paper)))


class SqlVenueSnapshotRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def issns_in_use(self) -> tuple[str, ...]:
        statement = (
            select(paper.c.issn)
            .distinct()
            .where(paper.c.issn.is_not(None), or_(library_scope(), _recommended()))
            .order_by(paper.c.issn)
        )
        return tuple(row.issn for row in self._db.fetch(statement))

    def fresh_issns(self, since: str) -> frozenset[str]:
        statement = select(venue_snapshot.c.issns).where(venue_snapshot.c.fetched_at >= since)
        return frozenset(
            issn for row in self._db.fetch(statement) for issn in json.loads(row.issns)
        )

    def save(self, records: tuple[OpenVenueRecord, ...]) -> None:
        with self._db.atomic():
            for record in records:
                self._db.write(
                    delete(venue_snapshot).where(
                        venue_snapshot.c.issn_l.in_(record.issns),
                        venue_snapshot.c.issn_l != record.issn_l,
                    )
                )
                values = {
                    "issn_l": record.issn_l,
                    "issns": json.dumps(record.issns),
                    **{name: getattr(record, name) for name in _FIELDS},
                }
                self._db.write(
                    insert(venue_snapshot)
                    .values(values)
                    .on_conflict_do_update(index_elements=["issn_l"], set_=values)
                )

    def lookup(self, issns: Collection[str]) -> Mapping[str, OpenVenueRecord]:
        if not issns:
            return {}
        rows = self._db.fetch(_LOOKUP.bindparams(issns=json.dumps(sorted(set(issns)))))
        return {row.matched_issn: _record(row) for row in rows}

    def stats(self) -> SnapshotStats:
        statement = select(
            func.count().label("venues"), func.max(venue_snapshot.c.fetched_at).label("latest")
        ).select_from(venue_snapshot)
        row = self._db.fetch(statement)[0]
        return SnapshotStats(int(row.venues), row.latest)
