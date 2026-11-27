from collections.abc import Callable
from typing import Literal

from fastapi import FastAPI, Query
from fastapi.responses import StreamingResponse
from pydantic import Field

from litgleaner.application import qa, qa_threads, qa_views
from litgleaner.application.qa_views import QAView
from litgleaner.domain.qa import QAAttachment, QAThread
from litgleaner.domain.reading import Annotation
from litgleaner.server.qa_streaming import qa_sse_response
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import _Body


class AttachmentBody(_Body):
    name: str = Field(min_length=1, max_length=120)
    media_type: str = Field(min_length=1, max_length=80)
    kind: Literal["text", "image"] = "text"
    content: str = Field(min_length=1, max_length=6_000_000)


class AskBody(_Body):
    text: str = Field(min_length=1, max_length=4000)
    selection: str | None = Field(default=None, min_length=1, max_length=6000)
    page: int | None = Field(default=None, ge=0, le=100_000)
    request_id: str = Field(min_length=1, max_length=100, pattern=r"^[a-zA-Z0-9_-]+$")
    attachments: list[AttachmentBody] = Field(default_factory=list, max_length=5)


class ThreadBody(_Body):
    scope: Literal["paper", "library", "canvas"]
    paper_id: str | None = None
    canvas_id: str | None = None


class TitleBody(_Body):
    title: str = Field(min_length=1, max_length=60)


def install_qa_routes(app: FastAPI, wake_interactive: Callable[[], None] | None = None) -> None:
    @app.get("/api/qa/threads")
    def threads(
        ctx: Context,
        scope: Literal["paper", "library", "canvas"],
        paper_id: str | None = None,
        canvas_id: str | None = None,
    ) -> tuple[QAThread, ...]:
        return qa_threads.list_threads(ctx, scope, paper_id, canvas_id)

    @app.post("/api/qa/threads", status_code=201)
    def create(ctx: Context, body: ThreadBody) -> QAThread:
        return qa_threads.create(ctx, body.scope, body.paper_id, body.canvas_id)

    @app.patch("/api/qa/threads/{thread_id}")
    def rename(ctx: Context, thread_id: str, body: TitleBody) -> QAThread:
        return qa_threads.rename(ctx, thread_id, body.title)

    @app.get("/api/qa/threads/{thread_id}/messages")
    def messages(
        ctx: Context, thread_id: str, limit: int = Query(default=50, ge=1, le=100)
    ) -> list[QAView]:
        return [qa_views.view(ctx, item) for item in qa.history(ctx, thread_id, limit)]

    @app.post("/api/qa/threads/{thread_id}/messages", status_code=202)
    def ask(ctx: Context, thread_id: str, body: AskBody) -> QAView:
        attachments = tuple(
            QAAttachment(item.name, item.media_type, item.kind, item.content)
            for item in body.attachments
        )
        question = qa.queue(
            ctx,
            thread_id,
            body.text,
            body.selection,
            body.page,
            request_id=body.request_id,
            attachments=attachments,
        )
        if wake_interactive is not None:
            wake_interactive()
        return qa_views.view(ctx, question)

    _install_question_routes(app)


def _install_question_routes(app: FastAPI) -> None:
    @app.get("/api/qa/questions/{question_id}")
    def question(ctx: Context, question_id: str) -> QAView:
        return qa_views.view(ctx, qa_views.question(ctx, question_id))

    @app.post("/api/qa/questions/{question_id}/annotation", status_code=201)
    def annotate(ctx: Context, question_id: str) -> Annotation:
        return qa_views.annotate(ctx, question_id)

    @app.get("/api/qa/questions/{question_id}/events")
    def events(ctx: Context, question_id: str) -> StreamingResponse:
        item = qa_views.view(ctx, qa_views.question(ctx, question_id))
        if item.answer is not None or item.state not in {"queued", "retrying"}:
            return qa_sse_response(ctx.qa_live.subscribe(question_id, enabled=False))
        return qa_sse_response(ctx.qa_live.subscribe(question_id))
