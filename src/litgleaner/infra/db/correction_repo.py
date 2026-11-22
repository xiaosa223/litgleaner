"""用户修正的论文元数据：只追加，按字段取最新一条。"""

from collections.abc import Iterable, Mapping

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from litgleaner.domain.correction import Correction
from litgleaner.infra.db.database import Database, requested_ids
from litgleaner.infra.db.schema import paper_correction


class SqlCorrectionRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def add(self, item: Correction) -> None:
        self._db.write(
            insert(paper_correction).values(
                id=item.id,
                paper_id=item.paper_id,
                field=item.field,
                value=item.value,
                created_at=item.created_at,
            )
        )

    def latest(self, paper_ids: Iterable[str]) -> Mapping[str, Mapping[str, str]]:
        rows = self._db.fetch(
            select(paper_correction)
            .where(paper_correction.c.paper_id.in_(requested_ids(paper_ids)))
            .order_by(paper_correction.c.created_at, paper_correction.c.id)
        )
        result: dict[str, dict[str, str]] = {}
        for row in rows:
            result.setdefault(row.paper_id, {})[row.field] = row.value
        return result
