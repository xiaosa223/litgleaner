from typing import Any, Literal

from sqlalchemy import Row, func, select, update
from sqlalchemy.dialects.sqlite import insert

from litgleaner.domain.qa import QAThread
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import qa_message, qa_thread


def _thread(row: Row[Any], last_question: str | None = None) -> QAThread:
    return QAThread(
        row.id,
        row.scope,
        row.paper_id,
        row.title,
        row.created_at,
        row.updated_at,
        last_question,
        row.canvas_id,
    )


class SqlQAThreads:
    def __init__(self, db: Database) -> None:
        self._db = db

    def add_thread(self, thread: QAThread) -> bool:
        return bool(
            self._db.write(
                insert(qa_thread)
                .values(
                    id=thread.id,
                    scope=thread.scope,
                    paper_id=thread.paper_id,
                    canvas_id=thread.canvas_id,
                    title=thread.title,
                    created_at=thread.created_at,
                    updated_at=thread.updated_at,
                )
                .on_conflict_do_nothing(index_elements=["id"])
            )
        )

    def thread(self, thread_id: str) -> QAThread | None:
        rows = self._db.fetch(select(qa_thread).where(qa_thread.c.id == thread_id))
        return _thread(rows[0]) if rows else None

    def threads(
        self,
        scope: Literal["paper", "library", "canvas"],
        paper_id: str | None = None,
        canvas_id: str | None = None,
    ) -> tuple[QAThread, ...]:
        recent = (
            select(qa_thread)
            .where(
                qa_thread.c.scope == scope,
                qa_thread.c.paper_id == paper_id,
                qa_thread.c.canvas_id == canvas_id,
            )
            .order_by(qa_thread.c.updated_at.desc(), qa_thread.c.id.desc())
            .limit(200)
            .cte("recent_threads")
        )
        latest = (
            select(
                qa_message.c.thread_id,
                qa_message.c.text,
                func.row_number()
                .over(
                    partition_by=qa_message.c.thread_id,
                    order_by=(qa_message.c.created_at.desc(), qa_message.c.id.desc()),
                )
                .label("position"),
            )
            .join(recent, qa_message.c.thread_id == recent.c.id)
            .where(qa_message.c.role == "question")
            .subquery()
        )
        rows = self._db.fetch(
            select(recent, latest.c.text.label("last_question"))
            .outerjoin(latest, (latest.c.thread_id == recent.c.id) & (latest.c.position == 1))
            .order_by(recent.c.updated_at.desc(), recent.c.id.desc())
        )
        return tuple(
            _thread(row, row.last_question[:200] if row.last_question else None) for row in rows
        )

    def empty_thread(
        self,
        scope: Literal["paper", "library", "canvas"],
        paper_id: str | None = None,
        canvas_id: str | None = None,
    ) -> QAThread | None:
        questions = select(qa_message.c.id).where(
            qa_message.c.thread_id == qa_thread.c.id,
            qa_message.c.role == "question",
        )
        rows = self._db.fetch(
            select(qa_thread)
            .where(
                qa_thread.c.scope == scope,
                qa_thread.c.paper_id == paper_id,
                qa_thread.c.canvas_id == canvas_id,
                ~questions.exists(),
            )
            .order_by(qa_thread.c.updated_at.desc(), qa_thread.c.id.desc())
            .limit(1)
        )
        return _thread(rows[0]) if rows else None

    def rename_thread(self, thread_id: str, title: str, now: str) -> bool:
        return bool(
            self._db.write(
                update(qa_thread)
                .where(qa_thread.c.id == thread_id)
                .values(title=title, updated_at=func.max(qa_thread.c.updated_at, now))
            )
        )

    def touch_thread(self, thread_id: str, now: str) -> bool:
        return bool(
            self._db.write(
                update(qa_thread)
                .where(qa_thread.c.id == thread_id)
                .values(updated_at=func.max(qa_thread.c.updated_at, now))
            )
        )
