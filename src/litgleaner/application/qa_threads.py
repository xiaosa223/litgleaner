from typing import Literal

from ulid import ULID

from litgleaner.application.context import AppContext
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.qa import QAThread


def get(ctx: AppContext, thread_id: str) -> QAThread:
    thread = ctx.store.qa.thread(thread_id)
    if thread is None:
        raise NotFound("会话不存在")
    return thread


def _scope(ctx: AppContext, scope: str, paper_id: str | None, canvas_id: str | None) -> None:
    valid = (
        (scope == "paper" and paper_id is not None and canvas_id is None)
        or (scope == "library" and paper_id is None and canvas_id is None)
        or (scope == "canvas" and paper_id is None and canvas_id is not None)
    )
    if not valid:
        raise InvalidRequest("问答会话的 scope 与 paper_id/canvas_id 不匹配")
    if paper_id is not None and ctx.store.papers.get(paper_id) is None:
        raise NotFound("论文不存在")
    if canvas_id is not None:
        canvas = ctx.store.canvases.get(canvas_id)
        if canvas is None:
            raise NotFound("画布不存在")


def create(
    ctx: AppContext,
    scope: Literal["paper", "library", "canvas"],
    paper_id: str | None = None,
    canvas_id: str | None = None,
) -> QAThread:
    _scope(ctx, scope, paper_id, canvas_id)
    now = ctx.now_iso()
    thread = QAThread(str(ULID()), scope, paper_id, "", now, now, None, canvas_id)
    with ctx.store.atomic():
        if existing := ctx.store.qa.empty_thread(scope, paper_id, canvas_id):
            return existing
        ctx.store.qa.add_thread(thread)
    return thread


def list_threads(
    ctx: AppContext,
    scope: Literal["paper", "library", "canvas"],
    paper_id: str | None = None,
    canvas_id: str | None = None,
) -> tuple[QAThread, ...]:
    _scope(ctx, scope, paper_id, canvas_id)
    return ctx.store.qa.threads(scope, paper_id, canvas_id)


def rename(ctx: AppContext, thread_id: str, title: str) -> QAThread:
    get(ctx, thread_id)
    if not title.strip() or not 1 <= len(title) <= 60:
        raise InvalidRequest("标题须为1–60字")
    ctx.store.qa.rename_thread(thread_id, title, ctx.now_iso())
    return get(ctx, thread_id)
