from collections.abc import Mapping
from typing import Any

from sqlalchemy import select, update

from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import delivery, public_review


class SqlPublicReviewRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def enqueue(self, record: Mapping[str, Any]) -> None:
        with self._db.atomic():
            found = self._db.fetch(
                select(public_review.c.id).where(
                    public_review.c.digest_id == record["digest_id"],
                    public_review.c.channel == record["channel"],
                )
            )
            if not found:
                changed = self._db.write(
                    update(delivery)
                    .where(
                        delivery.c.digest_id == record["digest_id"],
                        delivery.c.channel == record["channel"],
                        delivery.c.status.in_(("pending", "failed")),
                    )
                    .values(status="pending_review", updated_at=record["created_at"])
                )
                if changed == 1:
                    self._db.write(public_review.insert().values(**record))

    def list(self, status: str = "pending") -> list[dict[str, Any]]:
        statement = select(public_review).order_by(public_review.c.created_at, public_review.c.id)
        if status != "all":
            statement = statement.where(public_review.c.status == status)
        return [dict(row._mapping) for row in self._db.fetch(statement)]

    def get(self, review_id: str) -> dict[str, Any] | None:
        rows = self._db.fetch(select(public_review).where(public_review.c.id == review_id))
        return dict(rows[0]._mapping) if rows else None

    def for_delivery(self, digest_id: str, channel: str) -> dict[str, Any] | None:
        rows = self._db.fetch(
            select(public_review).where(
                public_review.c.digest_id == digest_id, public_review.c.channel == channel
            )
        )
        return dict(rows[0]._mapping) if rows else None

    def claim(self, review_id: str, now: str) -> bool:
        with self._db.atomic():
            record = self.get(review_id)
            if record is None or record["status"] != "pending":
                return False
            return (
                self._db.write(
                    update(delivery)
                    .where(
                        delivery.c.digest_id == record["digest_id"],
                        delivery.c.channel == record["channel"],
                        delivery.c.status == "pending_review",
                    )
                    .values(status="sending", updated_at=now)
                )
                == 1
            )

    def release(self, review_id: str) -> None:
        record = self.get(review_id)
        if record is not None:
            self._db.write(
                update(delivery)
                .where(
                    delivery.c.digest_id == record["digest_id"],
                    delivery.c.channel == record["channel"],
                    delivery.c.status == "sending",
                )
                .values(status="pending_review")
            )

    def decide(self, review_id: str, status: str, now: str) -> None:
        self._db.write(
            update(public_review)
            .where(public_review.c.id == review_id, public_review.c.status == "pending")
            .values(status=status, decided_at=now)
        )
