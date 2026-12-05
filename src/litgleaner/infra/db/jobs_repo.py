"""任务队列。"""

import json
from collections.abc import Iterable
from typing import Any

from sqlalchemy import Row, case, delete, func, select, text, update
from sqlalchemy.dialects.sqlite import insert

from litgleaner.infra.db.database import Database, requested_ids
from litgleaner.infra.db.schema import fulltext, job
from litgleaner.ports.store import Job, JobSpec, JobStatus
from litgleaner.ports.survey_progress import ProgressJob

_RETRY_DEAD = """
WITH eligible AS MATERIALIZED (
    SELECT child.key FROM job child WHERE child.status='dead' AND (
        child.stage!='survey_child' OR CASE WHEN json_valid(child.payload) THEN (
            json_type(child.payload,'$.survey_run_id')='text' AND
            length(trim(json_extract(child.payload,'$.survey_run_id')))>0 AND
            json_type(child.payload,'$.survey_iteration')='integer' AND
            json_extract(child.payload,'$.survey_iteration')>=1 AND
            EXISTS (
                SELECT 1 FROM job parent
                WHERE parent.key='survey:'||json_extract(child.payload,'$.survey_run_id')
                  AND parent.status='pending'
            ) AND NOT EXISTS (
                SELECT 1 FROM survey_round r
                WHERE r.run_id=json_extract(child.payload,'$.survey_run_id')
                  AND r.iteration=json_extract(child.payload,'$.survey_iteration')
            )
        ) ELSE 0 END
    )
)
UPDATE job SET status='pending',attempts=0,next_run_at=:now,updated_at=:now,
    first_deferred_at=NULL,wait_source=NULL,pending_outcome=NULL,last_error=NULL
WHERE key IN (SELECT key FROM eligible)
RETURNING key,stage,CASE WHEN json_valid(payload) THEN
    CASE WHEN json_type(payload,'$.paper_id')='text' THEN json_extract(payload,'$.paper_id') END
END AS paper_id
"""


def _to_job(row: Row[Any]) -> Job:
    return Job(
        key=row.key,
        stage=row.stage,
        payload=json.loads(row.payload),
        status=row.status,
        attempts=row.attempts,
        last_error=row.last_error,
        first_deferred_at=row.first_deferred_at,
        wait_source=row.wait_source,
        pending_outcome=row.pending_outcome,
    )


def _retried_stage(row: Row[Any]) -> str:
    if row.stage != "survey_child":
        return str(row.stage)
    parts = row.key.split(":", 4)
    return str(parts[3]) if len(parts) == 5 and parts[0] == "survey_child" else ""


class SqlJobRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def enqueue(self, spec: JobSpec, now: str, *, reopen: bool = False) -> bool:
        """幂等：同样的键只会执行一次。reopen 时，已完成的任务会被重新放回队列。"""
        statement = insert(job).values(
            key=spec.key,
            stage=spec.stage,
            payload=json.dumps(spec.payload, ensure_ascii=False, sort_keys=True),
            status="pending",
            attempts=0,
            next_run_at=now,
            created_at=now,
            updated_at=now,
        )
        if reopen:
            statement = statement.on_conflict_do_update(
                index_elements=["key"],
                set_={
                    "status": "pending",
                    "attempts": 0,
                    "next_run_at": now,
                    "updated_at": now,
                    "first_deferred_at": None,
                    "wait_source": None,
                    "pending_outcome": None,
                },
                where=job.c.status == "done",
            )
        else:
            statement = statement.on_conflict_do_nothing()
        return self._db.write(statement) > 0

    def reopen(self, key: str, now: str) -> None:
        self._reopen(key, now, dead_only=False)

    def reopen_dead(self, key: str, now: str) -> None:
        self._reopen(key, now, dead_only=True)

    def _reopen(self, key: str, now: str, *, dead_only: bool) -> None:
        statement = update(job).where(job.c.key == key)
        if dead_only:
            statement = statement.where(job.c.status == "dead")
        self._db.write(
            statement.values(
                status="pending",
                attempts=0,
                last_error=None,
                next_run_at=now,
                updated_at=now,
                first_deferred_at=None,
                wait_source=None,
                pending_outcome=None,
            )
        )

    def get(self, key: str) -> Job | None:
        rows = self._db.fetch(select(job).where(job.c.key == key))
        return _to_job(rows[0]) if rows else None

    def due(self, stage: str, now: str) -> tuple[Job, ...]:
        rows = self._db.fetch(
            select(job)
            .where(job.c.stage == stage, job.c.status == "pending", job.c.next_run_at <= now)
            .order_by(job.c.created_at, job.c.key)
        )
        return tuple(_to_job(row) for row in rows)

    def mark_done(self, key: str, now: str) -> None:
        self._db.write(
            update(job)
            .where(job.c.key == key)
            .values(
                status="done",
                last_error=None,
                updated_at=now,
                wait_source=None,
                pending_outcome=None,
            )
        )

    def record_completion(self, key: str) -> None:
        self._db.write(
            update(job)
            .where(job.c.key == key, job.c.status == "pending")
            .values(pending_outcome="done")
        )

    def record_terminal_failure(self, key: str, error: str, now: str) -> None:
        self._db.write(
            update(job)
            .where(job.c.key == key, job.c.status == "pending")
            .values(
                pending_outcome="dead",
                last_error=error,
                updated_at=now,
                first_deferred_at=None,
                wait_source=None,
            )
        )

    def delay_cleanup(self, key: str, next_run_at: str, now: str) -> None:
        self._db.write(
            update(job)
            .where(job.c.key == key, job.c.pending_outcome == "dead")
            .values(next_run_at=next_run_at, updated_at=now)
        )

    def mark_retry(self, key: str, error: str, next_run_at: str, now: str) -> None:
        self._db.write(
            update(job)
            .where(job.c.key == key)
            .values(
                attempts=job.c.attempts + 1,
                last_error=error,
                wait_source=None,
                next_run_at=next_run_at,
                updated_at=now,
            )
        )

    def postpone(
        self,
        key: str,
        error: str,
        next_run_at: str,
        now: str,
        *,
        wait_source: str | None = None,
    ) -> None:
        """推迟但不计失败次数，用于额度用完、外部任务仍在处理等情况。"""
        self._db.write(
            update(job)
            .where(job.c.key == key)
            .values(
                last_error=error,
                next_run_at=next_run_at,
                updated_at=now,
                first_deferred_at=func.coalesce(job.c.first_deferred_at, now),
                wait_source=wait_source,
            )
        )

    def mark_dead(self, key: str, error: str, now: str) -> None:
        self._db.write(
            update(job)
            .where(job.c.key == key)
            .values(
                status="dead",
                attempts=job.c.attempts + 1,
                last_error=error,
                updated_at=now,
                wait_source=None,
                pending_outcome=None,
            )
        )

    def clear_external_wait(self, key: str) -> None:
        self._db.write(update(job).where(job.c.key == key).values(first_deferred_at=None))

    def clear_wait_source(self, key: str) -> None:
        self._db.write(update(job).where(job.c.key == key).values(wait_source=None))

    def list_by_status(self, status: JobStatus, *, stage: str | None = None) -> tuple[Job, ...]:
        statement = select(job).where(job.c.status == status)
        if stage is not None:
            statement = statement.where(job.c.stage == stage)
        rows = self._db.fetch(statement.order_by(job.c.key))
        return tuple(_to_job(row) for row in rows)

    def count_by_prefix(self, prefix: str) -> dict[str, int]:
        """LIKE 会把下划线当通配符，所以按键的范围比较精确匹配前缀。"""
        rows = self._db.fetch(
            select(job.c.status, func.count().label("n"))
            .where(job.c.key >= prefix, job.c.key < prefix + "\U0010ffff")
            .group_by(job.c.status)
        )
        return {str(row.status): int(row.n) for row in rows}

    def list_by_prefix(self, prefix: str) -> tuple[ProgressJob, ...]:
        rows = self._db.fetch(
            select(job)
            .where(job.c.key >= prefix, job.c.key < prefix + "\U0010ffff")
            .order_by(job.c.key)
        )
        return tuple(
            ProgressJob(
                row.key,
                json.loads(row.payload),
                row.status,
                row.last_error,
                row.first_deferred_at,
                row.updated_at,
                row.next_run_at,
                row.wait_source,
            )
            for row in rows
        )

    def retry_waiting(self, prefix: str, now: str) -> int:
        return self._db.write(
            update(job)
            .where(
                job.c.key >= prefix,
                job.c.key < prefix + "\U0010ffff",
                job.c.stage == "survey_child",
                job.c.status == "pending",
                job.c.next_run_at > now,
                job.c.last_error.startswith("WaitingForWork:", autoescape=True),
            )
            .values(next_run_at=now)
        )

    def retry_dead(self, now: str) -> int:
        # 固定更新前的 eligible，父任务本次复活不能反过来使终态 child 变为可重试。
        with self._db.atomic():
            rows = self._db.fetch(text(_RETRY_DEAD).bindparams(now=now))
            self._restore_fulltext(rows, now)
        return len(rows)

    def _restore_fulltext(self, rows: Iterable[Row[Any]], now: str) -> None:
        papers: dict[str, set[str]] = {"acquire": set(), "parse": set(), "extract": set()}
        retry_keys: list[str] = []
        for row in rows:
            stage = _retried_stage(row)
            if row.paper_id is not None and stage in papers:
                papers[stage].add(row.paper_id)
                if stage != "acquire":
                    retry_keys.append(row.key)
        if retry_keys:
            self._db.write(
                update(job)
                .where(job.c.key.in_(requested_ids(retry_keys)))
                .values(payload=func.json_set(job.c.payload, "$.retry_current", func.json("true")))
            )
        if not any(papers.values()):
            return
        failed = fulltext.c.status == "failed"
        has_input = fulltext.c.pdf_sha256.is_not(None) | fulltext.c.source_sha256.is_not(None)
        has_doc = fulltext.c.doc_key.is_not(None)
        parse_or_extract = papers["parse"] | papers["extract"]
        parsed = (
            fulltext.c.paper_id.in_(requested_ids(papers["extract"] - papers["parse"])) & has_doc
        )
        available = fulltext.c.paper_id.in_(requested_ids(parse_or_extract | papers["acquire"])) & (
            has_input | has_doc
        )
        self._db.write(
            update(fulltext)
            .where(failed, parsed | available)
            .values(status=case((parsed, "parsed"), else_="available"), updated_at=now)
        )
        self._db.write(
            delete(fulltext).where(
                failed,
                ~has_input,
                ~has_doc,
                fulltext.c.paper_id.in_(requested_ids(papers["acquire"] | parse_or_extract)),
            )
        )
