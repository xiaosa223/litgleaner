from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Literal

from litgleaner.application.context import AppContext
from litgleaner.application.documents import save_input
from litgleaner.application.stages.base import Stage
from litgleaner.domain.errors import (
    InvalidRequest,
    LitGleanerError,
    NotFound,
    PermanentError,
    WaitingForWork,
)
from litgleaner.ports.fulltext import FullTextRequest
from litgleaner.ports.store import FullTextState, JobSpec

STAGE = "institutional_pdf"


@dataclass(frozen=True)
class InstitutionalPdf:
    status: Literal["unavailable", "idle", "pending", "failed", "ready"]
    detail: str | None = None


def _key(paper_id: str) -> str:
    return f"{STAGE}:{paper_id}"


def _request(ctx: AppContext, paper_id: str) -> FullTextRequest:
    paper = ctx.store.papers.get(paper_id)
    if paper is None:
        raise NotFound("没有找到这篇论文")
    aliases = ctx.store.papers.aliases_of(paper_id)
    return FullTextRequest(paper_id, paper.title, aliases)


def status(ctx: AppContext, paper_id: str) -> InstitutionalPdf:
    request = _request(ctx, paper_id)
    state = ctx.store.papers.get_fulltext(paper_id)
    if state and state.pdf_sha256:
        return InstitutionalPdf("ready")
    if ctx.institutional_fulltext is None or not any(a.scheme == "doi" for a in request.aliases):
        return InstitutionalPdf("unavailable")
    job = ctx.store.jobs.get(_key(paper_id))
    if job is None or job.status == "done":
        return InstitutionalPdf("idle")
    if job.status == "pending":
        return InstitutionalPdf("pending")
    return InstitutionalPdf("failed", _reason(job.last_error))


def _reason(error: str | None) -> str:
    return (error or "机构下载未完成").removeprefix(f"{PermanentError.__name__}: ")


def queue(ctx: AppContext, paper_id: str) -> InstitutionalPdf:
    with ctx.store.atomic():
        current = status(ctx, paper_id)
        if current.status == "unavailable":
            raise InvalidRequest("机构下载未配置，或这篇论文没有 DOI")
        if current.status == "idle":
            ctx.store.jobs.enqueue(
                JobSpec(_key(paper_id), STAGE, {"paper_id": paper_id}), ctx.now_iso(), reopen=True
            )
        elif current.status == "failed":
            ctx.store.jobs.reopen(_key(paper_id), ctx.now_iso())
        else:
            return current
    return InstitutionalPdf("pending")


class InstitutionalPdfStage(Stage):
    name = STAGE

    def plan(self, ctx: AppContext) -> Iterable[JobSpec]:
        return ()

    def process(self, ctx: AppContext, payload: Mapping[str, Any]) -> None:
        paper_id = str(payload["paper_id"])
        if status(ctx, paper_id).status == "ready":
            return
        provider = ctx.institutional_fulltext
        if provider is None:
            raise PermanentError("机构下载尚未启用")
        try:
            found = provider.fetch(_request(ctx, paper_id))
        except WaitingForWork as error:
            if error.source:
                raise
            raise PermanentError(f"机构下载未完成：{error}。确认登录和学校订阅后可重试") from error
        except LitGleanerError as error:
            raise PermanentError(f"机构下载未完成：{error}。确认登录和学校订阅后可重试") from error
        if (
            found is None
            or found.license_basis != "subscribed"
            or not found.content.startswith(b"%PDF-")
        ):
            raise PermanentError("没有取得已核验的订阅 PDF")
        with ctx.store.atomic():
            current = ctx.store.papers.get_fulltext(paper_id)
            if current and current.pdf_sha256:
                return
            artifact = save_input(ctx, found)
            now = ctx.now_iso()
            ctx.store.papers.add_artifact(artifact, now)
            ctx.store.papers.save_fulltext(
                replace(
                    current or FullTextState(paper_id, "available"),
                    status="available",
                    pdf_sha256=artifact.sha256,
                    provider=found.provider,
                    license_basis=found.license_basis,
                ),
                now,
            )
