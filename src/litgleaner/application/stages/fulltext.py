"""取全文和解析。只处理初筛通过的论文和用户添加的论文，这是控制成本和存储的关键。"""

import logging
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from typing import Any, cast

from litgleaner.application.activity import current_job_key
from litgleaner.application.citations import ingest_parsed
from litgleaner.application.context import AppContext
from litgleaner.application.documents import (
    document_digest,
    load_chunks,
    parse_job_key,
    pdf_key,
    save_document,
    save_input,
    save_parser_raw,
    structured_key,
    structured_parser,
)
from litgleaner.application.fulltext_retry import pending_retries
from litgleaner.application.paper_mentions import index_body
from litgleaner.application.stages.base import Stage, commit_job_effect
from litgleaner.application.topics import active_topics
from litgleaner.domain.errors import LitGleanerError, PermanentError, WaitingForWork
from litgleaner.ports.fulltext import (
    FullText,
    FullTextProvider,
    FullTextRequest,
    StructuredText,
    StructuredTextProvider,
)
from litgleaner.ports.parser import ParseResult
from litgleaner.ports.store import Artifact, FullTextState, JobSpec

logger = logging.getLogger(__name__)
_PDF_MAGIC = b"%PDF-"


def first_available(
    providers: Sequence[FullTextProvider],
    request: FullTextRequest,
    *,
    on_attempt: Callable[[str], None] | None = None,
) -> FullText | None:
    """按配置顺序尝试。单个来源出错不影响后面的来源；都没拿到且有过错误时，
    抛出第一个错误交给调度重试，而不是把论文错标成“没有全文”。"""
    return _first_text(providers, request, _fetch_pdf, on_attempt)


def first_structured(
    providers: Sequence[FullTextProvider],
    request: FullTextRequest,
    *,
    on_attempt: Callable[[str], None] | None = None,
) -> StructuredText | None:
    capable = [
        cast(StructuredTextProvider, provider)
        for provider in providers
        if isinstance(provider, StructuredTextProvider)
    ]
    return _first_text(capable, request, lambda p, r: p.fetch_structured(r), on_attempt)


def _fetch_pdf(provider: FullTextProvider, request: FullTextRequest) -> FullText | None:
    found = provider.fetch(request)
    if found is None or found.content.startswith(_PDF_MAGIC):
        return found
    logger.warning("%s 返回的内容不是 PDF，已忽略：%s", provider.name, request.paper_id)
    return None


def _first_text[P: (FullTextProvider, StructuredTextProvider), T](
    providers: Sequence[P],
    request: FullTextRequest,
    fetch: Callable[[P, FullTextRequest], T | None],
    on_attempt: Callable[[str], None] | None,
) -> T | None:
    errors: list[LitGleanerError] = []
    for provider in providers:
        if on_attempt is not None:
            on_attempt(provider.name)
        try:
            found = fetch(provider, request)
        except LitGleanerError as error:
            logger.warning("全文来源 %s 出错：%s", provider.name, error)
            errors.append(
                WaitingForWork(str(error), error.retry_after_seconds, source=provider.name)
                if isinstance(error, WaitingForWork)
                else error
            )
            continue
        if found is not None:
            return found
    retryable = [error for error in errors if not isinstance(error, PermanentError)]
    if retryable or errors:
        raise next(
            (error for error in retryable if isinstance(error, WaitingForWork)),
            (retryable or errors)[0],
        )
    return None


def _acquire(
    ctx: AppContext, request: FullTextRequest
) -> tuple[FullText | None, StructuredText | None]:
    active_key = current_job_key.get()
    key = active_key or f"acquire:{request.paper_id}"
    if active_key is None:
        ctx.activity.register(key, request.paper_id, "acquire", ctx.now_iso())
    try:
        errors: list[LitGleanerError] = []

        def attempt[T](fetch: Callable[[], T | None]) -> T | None:
            try:
                return fetch()
            except LitGleanerError as error:
                errors.append(error)
                return None

        def on_attempt(provider: str) -> None:
            ctx.activity.set_provider(key, provider)

        pdf = attempt(lambda: first_available(ctx.fulltext, request, on_attempt=on_attempt))
        structured = attempt(lambda: first_structured(ctx.fulltext, request, on_attempt=on_attempt))
        if pdf is None and structured is None and errors:
            raise next(
                (error for error in errors if not isinstance(error, PermanentError)), errors[0]
            )
        return pdf, structured
    finally:
        if active_key is None:
            ctx.activity.clear(key)


def _has_input(state: FullTextState | None) -> bool:
    return bool(state and (state.pdf_sha256 or state.source_sha256))


def acquire_job(paper_id: str) -> JobSpec:
    return JobSpec(f"acquire:{paper_id}", "acquire", {"paper_id": paper_id})


def _needs_acquisition(state: FullTextState | None) -> bool:
    return not _has_input(state) or bool(
        state and state.status == "failed" and not state.pdf_sha256
    )


class AcquireStage(Stage):
    name = "acquire"
    concurrent = True

    def plan(self, ctx: AppContext) -> Iterable[JobSpec]:
        papers = {
            paper_id
            for topic in active_topics(ctx).values()
            for paper_id in ctx.store.judgments.relevant_without_fulltext(
                topic.id, topic.topic_hash
            )
        }
        papers.update(ctx.store.inbox.papers_without_fulltext())  # 用户添加的论文不要求通过初筛
        for paper_id in sorted(papers):
            yield acquire_job(paper_id)

    def process(self, ctx: AppContext, payload: Mapping[str, Any]) -> None:
        paper_id = payload["paper_id"]
        current = ctx.store.papers.get_fulltext(paper_id)
        if not _needs_acquisition(current):
            return
        paper = ctx.store.papers.get(paper_id)
        if paper is None:
            raise ValueError(f"论文不存在：{paper_id}")
        request = FullTextRequest(paper_id, paper.title, ctx.store.papers.aliases_of(paper_id))
        pdf, source = _acquire(ctx, request)
        pdf_artifact = save_input(ctx, pdf) if pdf is not None else None
        source_artifact = save_input(ctx, source) if source is not None else None
        primary = pdf or source
        now = ctx.now_iso()
        with commit_job_effect(ctx):
            current = ctx.store.papers.get_fulltext(paper_id)
            if not _needs_acquisition(current) or (_has_input(current) and pdf is None):
                return
            for artifact in (pdf_artifact, source_artifact):
                if artifact is not None:
                    ctx.store.papers.add_artifact(artifact, now)
            ctx.store.papers.save_fulltext(
                FullTextState(
                    paper_id,
                    "available" if primary else "unavailable",
                    pdf_sha256=pdf_artifact.sha256 if pdf_artifact else None,
                    provider=primary.provider if primary else None,
                    license_basis=primary.license_basis if primary else None,
                    source_sha256=source_artifact.sha256
                    if source_artifact
                    else (current.source_sha256 if current else None),
                    source_format=source.format
                    if source
                    else current.source_format
                    if current
                    else None,
                    source_provider=source.provider
                    if source
                    else current.source_provider
                    if current
                    else None,
                ),
                now,
            )

    def on_dead(self, ctx: AppContext, payload: Mapping[str, Any]) -> None:
        """取全文彻底失败时仍然按摘要评估，论文不能因此从系统里消失。"""
        with ctx.store.atomic():
            state = ctx.store.papers.get_fulltext(payload["paper_id"])
            if not _has_input(state):
                ctx.store.papers.save_fulltext(
                    FullTextState(payload["paper_id"], "failed"), ctx.now_iso()
                )


class ParseStage(Stage):
    name = "parse"
    concurrent = True

    def plan(
        self, ctx: AppContext, *, retrying: Collection[str] | None = None
    ) -> Iterable[JobSpec]:
        if retrying is None:
            retrying = pending_retries(ctx, self.name)
        for paper_id in ctx.store.papers.papers_with_fulltext_status("available"):
            if paper_id in retrying:
                continue
            state = ctx.store.papers.get_fulltext(paper_id)
            if state and (key := parse_job_key(ctx, state)):
                yield JobSpec(key, self.name, {"paper_id": paper_id})

    def process(self, ctx: AppContext, payload: Mapping[str, Any]) -> None:
        state = ctx.store.papers.get_fulltext(payload["paper_id"])
        if state is None:
            raise PermanentError(f"没有可解析的全文：{payload['paper_id']}")
        parsed, alignment_sha256 = _parse(ctx, state)
        document = parsed.document
        key, stored = save_document(ctx, document, alignment_sha256=alignment_sha256)
        raw_key = save_parser_raw(ctx, document, parsed.raw, alignment_sha256=alignment_sha256)
        chunked = load_chunks(ctx, key)
        now = ctx.now_iso()
        sha256 = document_digest(document, alignment_sha256)
        with commit_job_effect(ctx):
            if ctx.store.papers.get_fulltext(state.paper_id) != state:
                return
            ctx.store.papers.add_artifact(
                Artifact(sha256, "doc", key, len(stored), document.parser_id, None), now
            )
            if raw_key:
                ctx.store.papers.add_artifact(
                    Artifact(
                        sha256, "parser_raw", raw_key[0], raw_key[1], document.parser_id, None
                    ),
                    now,
                )
            ctx.store.papers.save_fulltext(
                replace(state, status="parsed", doc_key=key, quality=chunked.quality), now
            )
            ctx.store.search.replace_document(state.paper_id, key, document.blocks)
            ingest_parsed(ctx, state.paper_id, document, chunked.references, now)
            if ctx.store.mentions.library((state.paper_id,)):
                index_body(ctx, state.paper_id, chunked)

    def on_dead(self, ctx: AppContext, payload: Mapping[str, Any]) -> None:
        paper_id = payload["paper_id"]
        state = ctx.store.papers.get_fulltext(paper_id)
        failed = replace(state, status="failed") if state else FullTextState(paper_id, "failed")
        ctx.store.papers.save_fulltext(failed, ctx.now_iso())


def _parse(ctx: AppContext, state: FullTextState) -> tuple[ParseResult, str | None]:
    pdf = ctx.blobs.get(pdf_key(state.pdf_sha256)) if state.pdf_sha256 else None
    parser = structured_parser(ctx, state)
    if parser is not None and state.source_sha256 is not None and state.source_format is not None:
        source = ctx.blobs.get(structured_key(state.source_sha256, state.source_format))
        try:
            parsed = parser.parse_structured(source, state.source_sha256, pdf)
            if not parsed.document.blocks:
                raise PermanentError("结构化解析未产生正文块")
        except PermanentError as error:
            if pdf is None:
                raise
            logger.warning("结构化全文解析失败，回退到 PDF：%s", error)
        else:
            return parsed, state.pdf_sha256
    if pdf is None or state.pdf_sha256 is None:
        raise PermanentError(f"没有可解析的全文：{state.paper_id}")
    return ctx.parser.parse(pdf, state.pdf_sha256), None
