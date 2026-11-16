from dataclasses import dataclass
from typing import Literal

from litgleaner.application import qa, reader
from litgleaner.application.context import AppContext
from litgleaner.domain.errors import BudgetExceeded, InvalidRequest, NotFound, TaskBudgetExceeded
from litgleaner.domain.qa import Answer, Question
from litgleaner.domain.reading import Annotation, NewAnnotation


@dataclass(frozen=True)
class QAView:
    question: Question
    answer: Answer | None
    state: Literal[
        "queued", "retrying", "done", "failed", "configuration_required", "budget_exceeded"
    ]
    code: str | None = None
    thread_id: str = ""


def question(ctx: AppContext, question_id: str) -> Question:
    item = ctx.store.qa.question(question_id)
    if item is None:
        raise NotFound("问答记录不存在")
    return item


def view(ctx: AppContext, item: Question) -> QAView:
    answer = ctx.store.qa.answer(item.id)
    if answer is not None:
        return QAView(item, answer, "done", thread_id=item.thread_id)
    job = ctx.store.jobs.get(qa.question_job_key(item.id))
    if job is None or job.status in {"dead", "done"}:
        return QAView(item, None, "failed", "question_failed", item.thread_id)
    if "ask" not in ctx.llm.routes:
        return QAView(
            item, None, "configuration_required", "model_configuration_required", item.thread_id
        )
    try:
        ctx.llm.check_budget("ask")
    except (BudgetExceeded, TaskBudgetExceeded):
        return QAView(item, None, "budget_exceeded", "budget_exceeded", item.thread_id)
    return QAView(item, None, "retrying" if job.attempts else "queued", thread_id=item.thread_id)


def annotate(ctx: AppContext, question_id: str) -> Annotation:
    item = question(ctx, question_id)
    if item.paper_id is None:
        raise InvalidRequest("全库问题没有当前论文，不能保存为论文批注")
    answer = ctx.store.qa.answer(question_id)
    if answer is None:
        raise InvalidRequest("请等待回答完成后再保存为批注")
    citations = [c for s in answer.statements for c in s.citations if c.paper_id == item.paper_id]
    note = NewAnnotation(
        item.paper_id,
        "note",
        citations[0].page if citations else item.page,
        None,
        citations[0].quote if citations else None,
        item.text,
        qa_question_id=item.id,
    )
    return reader.add_annotation(ctx, note)
