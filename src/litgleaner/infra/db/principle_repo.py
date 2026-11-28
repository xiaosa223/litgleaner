from sqlalchemy import select

from litgleaner.domain.principle import PrincipleResult
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import explanation


class SqlPrincipleRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def get(self, paper_id: str, fingerprint: str, mode: str) -> PrincipleResult | None:
        rows = self._db.fetch(
            select(explanation.c.data).where(
                explanation.c.paper_id == paper_id,
                explanation.c.kind == "principle",
                explanation.c.fingerprint == fingerprint,
                explanation.c.producer_version == mode,
            )
        )
        return PrincipleResult.model_validate_json(rows[0].data) if rows else None

    def latest(self, paper_id: str) -> PrincipleResult | None:
        rows = self._db.fetch(
            select(explanation.c.data)
            .where(explanation.c.paper_id == paper_id, explanation.c.kind == "principle")
            .order_by(explanation.c.created_at.desc(), explanation.c.id.desc())
            .limit(1)
        )
        return PrincipleResult.model_validate_json(rows[0].data) if rows else None

    def add(
        self, paper_id: str, fingerprint: str, result: PrincipleResult, language: str, now: str
    ) -> PrincipleResult:
        with self._db.atomic():
            found = self.get(paper_id, fingerprint, result.mode)
            if found is not None:
                return found
            self._db.write(
                explanation.insert().values(
                    id=result.id,
                    paper_id=paper_id,
                    kind="principle",
                    fingerprint=fingerprint,
                    producer_version=result.mode,
                    reading_language=language,
                    created_at=now,
                    data=result.model_dump_json(),
                )
            )
        return result
