"""问答只追加：问题按请求去重，答案按问题去重，原始内容永不覆盖。"""

import json
from dataclasses import asdict
from typing import Any

from sqlalchemy import Row, func, select, update
from sqlalchemy.dialects.sqlite import insert

from litgleaner.domain.language import LanguageCode
from litgleaner.domain.qa import Answer, Citation, NoteCitation, QAAttachment, Question, Statement
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.qa_threads_repo import SqlQAThreads
from litgleaner.infra.db.schema import qa_message, qa_thread


def _question(row: Row[Any]) -> Question:
    data = json.loads(row.data)
    attachments = tuple(
        QAAttachment(
            str(item["name"]),
            str(item["media_type"]),
            "image" if item.get("kind") == "image" else "text",
            str(item.get("content", "")),
        )
        for item in data.get("attachments", ())
        if isinstance(item, dict) and item.get("name") and item.get("media_type")
    )
    return Question(
        row.id,
        row.paper_id,
        row.request_id,
        row.text,
        data["selection"],
        row.page,
        data["reading_language"],
        row.created_at,
        row.thread_id,
        attachments,
        data.get("canvas_id"),
    )


def _answer(row: Row[Any]) -> Answer:
    data = json.loads(row.data)
    statements = tuple(
        Statement(
            item["text"],
            tuple(Citation(**citation) for citation in item["citations"]),
            item["inference"],
            tuple(NoteCitation(**citation) for citation in item.get("note_citations", ())),
            tuple(item.get("mentioned_paper_ids", ())),
        )
        for item in data["statements"]
    )
    return Answer(
        row.id,
        row.paper_id,
        row.parent_id,
        statements,
        data["model"],
        data["producer_version"],
        data["input_hash"],
        row.created_at,
        data.get("context", {}),
        data.get("request_producer_version"),
    )


def _answer_data(answer: Answer) -> tuple[dict[str, Any], int | None]:
    data: dict[str, Any] = {
        "statements": [asdict(statement) for statement in answer.statements],
        "model": answer.model,
        "producer_version": answer.producer_version,
        "input_hash": answer.input_hash,
    }
    if answer.context:
        data["context"] = dict(answer.context)
    if answer.request_producer_version is not None:
        data["request_producer_version"] = answer.request_producer_version
    page = next(
        (
            citation.page
            for statement in answer.statements
            for citation in statement.citations
            if citation.paper_id == answer.paper_id
        ),
        None,
    )
    return data, page


class SqlQARepo(SqlQAThreads):
    def __init__(self, db: Database) -> None:
        super().__init__(db)

    def add_question(self, question: Question) -> bool:
        data: dict[str, Any] = {
            "selection": question.selection,
            "reading_language": question.reading_language,
        }
        if question.attachments:
            data["attachments"] = [
                {
                    "name": item.name,
                    "media_type": item.media_type,
                    "kind": item.kind,
                    **({"content": item.content} if item.content else {}),
                }
                for item in question.attachments
            ]
        if question.canvas_id is not None:
            data["canvas_id"] = question.canvas_id
        with self._db.atomic():
            inserted = bool(
                self._db.write(
                    insert(qa_message)
                    .values(
                        id=question.id,
                        paper_id=question.paper_id,
                        thread_id=question.thread_id,
                        role="question",
                        parent_id=None,
                        request_id=question.request_id,
                        text=question.text,
                        page=question.page,
                        data=json.dumps(data, ensure_ascii=False),
                        created_at=question.created_at,
                    )
                    .on_conflict_do_nothing(index_elements=["thread_id", "request_id"])
                )
            )
            if inserted:
                self._db.write(
                    update(qa_thread)
                    .where(
                        qa_thread.c.id == question.thread_id,
                        qa_thread.c.title == "",
                    )
                    .values(title=question.text[:30])
                )
                self.touch_thread(question.thread_id, question.created_at)
            return inserted

    def question(self, question_id: str) -> Question | None:
        rows = self._db.fetch(
            select(qa_message).where(
                qa_message.c.id == question_id,
                qa_message.c.role == "question",
            )
        )
        return _question(rows[0]) if rows else None

    def by_request(self, thread_id: str, request_id: str) -> Question | None:
        rows = self._db.fetch(
            select(qa_message).where(
                qa_message.c.thread_id == thread_id,
                qa_message.c.request_id == request_id,
                qa_message.c.role == "question",
            )
        )
        return _question(rows[0]) if rows else None

    def thread_questions(self, thread_id: str, limit: int = 50) -> tuple[Question, ...]:
        if limit <= 0:
            return ()
        rows = self._db.fetch(
            select(qa_message)
            .where(
                qa_message.c.thread_id == thread_id,
                qa_message.c.role == "question",
            )
            .order_by(qa_message.c.created_at.desc(), qa_message.c.id.desc())
            .limit(limit)
        )
        return tuple(_question(row) for row in reversed(rows))

    def completed_questions(
        self, thread_id: str, before: tuple[str, str], language: LanguageCode, limit: int = 4
    ) -> tuple[Question, ...]:
        if limit <= 0:
            return ()
        replies = qa_message.alias("replies")
        completed = (
            select(replies.c.id)
            .where(
                replies.c.parent_id == qa_message.c.id,
                replies.c.role == "answer",
                replies.c.created_at <= before[0],
                func.json_array_length(replies.c.data, "$.statements") > 0,
            )
            .exists()
        )
        rows = self._db.fetch(
            select(qa_message)
            .where(
                qa_message.c.thread_id == thread_id,
                qa_message.c.role == "question",
                qa_message.c.created_at <= before[0],
                qa_message.c.id != before[1],
                func.json_extract(qa_message.c.data, "$.reading_language") == language,
                completed,
            )
            .order_by(qa_message.c.created_at.desc(), qa_message.c.id.desc())
            .limit(limit)
        )
        return tuple(_question(row) for row in reversed(rows))

    def answer(self, question_id: str) -> Answer | None:
        rows = self._db.fetch(
            select(qa_message).where(
                qa_message.c.parent_id == question_id,
                qa_message.c.role == "answer",
            )
        )
        return _answer(rows[0]) if rows else None

    def add_answer(self, answer: Answer) -> bool:
        data, page = _answer_data(answer)
        with self._db.atomic():
            inserted = self._insert_answer(answer, data, page)
            if inserted:
                question = self.question(answer.question_id)
                if question is not None:
                    self.touch_thread(question.thread_id, answer.created_at)
            return inserted

    def _insert_answer(self, answer: Answer, data: dict[str, Any], page: int | None) -> bool:
        return bool(
            self._db.write(
                insert(qa_message)
                .values(
                    id=answer.id,
                    paper_id=answer.paper_id,
                    thread_id=select(qa_message.c.thread_id)
                    .where(qa_message.c.id == answer.question_id)
                    .scalar_subquery(),
                    role="answer",
                    parent_id=answer.question_id,
                    request_id=None,
                    text="\n".join(statement.text for statement in answer.statements),
                    page=page,
                    data=json.dumps(data, ensure_ascii=False),
                    created_at=answer.created_at,
                )
                .on_conflict_do_nothing(index_elements=["parent_id"])
            )
        )
