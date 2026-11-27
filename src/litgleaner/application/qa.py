"""用户确认的论文问答：幂等排队、限定原文上下文、核验后保存回答。"""

import base64
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

from ulid import ULID

from litgleaner.application import qa_threads
from litgleaner.application.context import AppContext
from litgleaner.application.qa_context import (
    qa_token_count,
)
from litgleaner.application.qa_memory_input import prepare
from litgleaner.application.qa_memory_run import process as process_memory
from litgleaner.application.stages.base import Stage
from litgleaner.domain.errors import InvalidRequest, NotFound, PermanentError
from litgleaner.domain.qa import Answer, QAAttachment, Question
from litgleaner.ports.llm import LLMImage
from litgleaner.ports.store import JobSpec

TASK = "ask"
_IMAGE_TYPES = frozenset({"image/png", "image/jpeg", "image/webp", "image/gif"})
_MAX_IMAGE_BYTES = 4_000_000


def question_job_key(question_id: str) -> str:
    return f"{TASK}:{question_id}"


def _same_request(
    question: Question,
    text: str,
    selection: str | None,
    page: int | None,
    attachments: tuple[QAAttachment, ...] = (),
) -> Question:
    if (question.text, question.selection, question.page, question.attachments) != (
        text,
        selection,
        page,
        attachments,
    ):
        raise InvalidRequest("同一个 request_id 已用于不同的问题内容")
    return question


def _normalize_attachments(
    items: Sequence[QAAttachment],
) -> tuple[tuple[QAAttachment, ...], tuple[LLMImage, ...]]:
    if len(items) > 5:
        raise InvalidRequest("单次提问最多附带 5 个附件")
    stored: list[QAAttachment] = []
    images: list[LLMImage] = []
    for item in items:
        name = item.name.strip()[:120]
        media_type = item.media_type.strip().lower()[:80]
        if not name or not media_type:
            raise InvalidRequest("附件名称与类型不能为空")
        if item.kind == "image":
            if media_type not in _IMAGE_TYPES:
                raise InvalidRequest("图片附件仅支持 PNG、JPEG、WebP 或 GIF")
            try:
                raw = base64.b64decode(item.content, validate=True)
            except ValueError:
                raise InvalidRequest("图片附件内容不是有效的 Base64") from None
            if not raw or len(raw) > _MAX_IMAGE_BYTES:
                raise InvalidRequest("单张图片附件不能超过 4 MB")
            stored.append(QAAttachment(name, media_type, "image", ""))
            images.append(LLMImage(media_type, item.content))
        else:
            content = item.content.strip()
            if not content or len(content) > 6000:
                raise InvalidRequest("文本附件不能为空，且需在 6000 字符以内")
            stored.append(QAAttachment(name, media_type, "text", content))
    return tuple(stored), tuple(images)


def _validate(
    text: str,
    selection: str | None,
    page: int | None,
    request_id: str,
    attachments: tuple[QAAttachment, ...],
    *,
    library: bool,
) -> None:
    if not request_id.strip() or len(request_id) > 200 or not text.strip() or len(text) > 6000:
        raise InvalidRequest("问题与 request_id 不能为空，且不得超过长度限制")
    if selection is not None and len(selection) > 6000:
        raise InvalidRequest("选区过长，请缩小到需要解释的段落")
    attached_text = " ".join(item.content for item in attachments if item.content)
    if qa_token_count(text + " " + (selection or "") + " " + attached_text) > 1600:
        raise InvalidRequest("问题、选区或附件过长，请缩小范围后提问")
    if library and (selection is not None or page is not None):
        raise InvalidRequest("全库或画布会话不接受选区或页码")


def queue(
    ctx: AppContext,
    thread_id: str,
    text: str,
    selection: str | None = None,
    page: int | None = None,
    *,
    request_id: str = "",
    attachments: Sequence[QAAttachment] = (),
) -> Question:
    thread = qa_threads.get(ctx, thread_id)
    paper_id = thread.paper_id
    stored_attachments, images = _normalize_attachments(attachments)
    if existing := ctx.store.qa.by_request(thread_id, request_id):
        return _same_request(existing, text, selection, page, stored_attachments)
    _validate(
        text,
        selection,
        page,
        request_id,
        stored_attachments,
        library=thread.scope != "paper",
    )
    question = Question(
        str(ULID()),
        paper_id,
        request_id,
        text,
        selection,
        page,
        ctx.settings.reading_language,
        ctx.now_iso(),
        thread_id,
        stored_attachments,
        thread.canvas_id,
    )
    return _enqueue(ctx, question, images)


def _enqueue(ctx: AppContext, question: Question, images: tuple[LLMImage, ...] = ()) -> Question:
    thread_id, text = question.thread_id, question.text
    context = prepare(ctx, question, images=images)
    spec = JobSpec(
        question_job_key(question.id),
        TASK,
        {
            "question_id": question.id,
            "doc_key": context["doc_key"],
            "document_hash": context["document_hash"],
            "chunker": ctx.settings.chunker.version,
            "context": context,
        },
    )
    with ctx.store.atomic():
        if not ctx.store.qa.add_question(question):
            existing = ctx.store.qa.by_request(thread_id, question.request_id)
            if existing is None:
                raise RuntimeError("问答记录冲突后无法读取原问题")
            return _same_request(
                existing, text, question.selection, question.page, question.attachments
            )
        ctx.store.jobs.enqueue(spec, ctx.now_iso())
    ctx.qa_live.start(question.id)
    return question


def history(ctx: AppContext, thread_id: str, limit: int = 50) -> tuple[Question, ...]:
    qa_threads.get(ctx, thread_id)
    return ctx.store.qa.thread_questions(thread_id, min(max(limit, 1), 100))


def answer(ctx: AppContext, question_id: str) -> Answer | None:
    if ctx.store.qa.question(question_id) is None:
        raise NotFound(f"问题不存在：{question_id}")
    return ctx.store.qa.answer(question_id)


class AskStage(Stage):
    name = TASK

    def plan(self, ctx: AppContext) -> Iterable[JobSpec]:
        return ()

    def process(self, ctx: AppContext, payload: Mapping[str, Any]) -> None:
        question_id = str(payload["question_id"])
        try:
            ctx.qa_live.mark_running(question_id)
            if ctx.store.qa.answer(question_id) is not None:
                return
            question = ctx.store.qa.question(question_id)
            if question is None:
                raise PermanentError("问答任务的问题不存在")
            context_data = payload.get("context")
            if not isinstance(context_data, Mapping):
                raise PermanentError("问答冻结来源缺失，请重新提问")
            ctx.qa_live.publish(question.id, "phase", "retrieving")
            process_memory(ctx, question, context_data)
            ctx.qa_live.publish(question.id, "final", question.id)
        except Exception as error:
            ctx.qa_live.publish(question_id, "error", str(error))
            raise
        finally:
            ctx.qa_live.finish(question_id)
