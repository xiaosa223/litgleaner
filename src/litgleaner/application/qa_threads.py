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


def _scope(ctx: AppContext, scope: str, paper_id: str | None) -> None:
    if scope not in {"paper", "library"} or (scope == "paper") != (paper_id is not None):
        raise InvalidRequest("论文会话必须指定论文，全库会话不能指定论文")
    if paper_id is not None and ctx.store.papers.get(paper_id) is None:
        raise NotFound("论文不存在")


def create(ctx: AppContext, scope: Literal["paper", "library"], paper_id: str | None) -> QAThread:
    _scope(ctx, scope, paper_id)
    now = ctx.now_iso()
    thread = QAThread(str(ULID()), scope, paper_id, "", now, now)
    with ctx.store.atomic():
        if existing := ctx.store.qa.empty_thread(scope, paper_id):
            return existing
        ctx.store.qa.add_thread(thread)
    return thread


def list_threads(
    ctx: AppContext, scope: Literal["paper", "library"], paper_id: str | None = None
) -> tuple[QAThread, ...]:
    _scope(ctx, scope, paper_id)
    return ctx.store.qa.threads(scope, paper_id)


def rename(ctx: AppContext, thread_id: str, title: str) -> QAThread:
    get(ctx, thread_id)
    if not title.strip() or not 1 <= len(title) <= 60:
        raise InvalidRequest("标题须为1–60字")
    ctx.store.qa.rename_thread(thread_id, title, ctx.now_iso())
    return get(ctx, thread_id)
