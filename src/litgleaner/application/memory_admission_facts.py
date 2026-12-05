"""首次入库只推进本篇论文的既有事实任务，不规划旧文库。"""

import logging

from litgleaner.application.context import AppContext
from litgleaner.application.documents import parse_job_key
from litgleaner.application.fulltext_retry import pending_retries
from litgleaner.application.job_runner import StageReport, run_stage
from litgleaner.application.stages.base import Stage
from litgleaner.application.stages.extract import (
    ExtractStage,
    extraction_input_hash,
    extraction_producer_version,
)
from litgleaner.application.stages.fulltext import AcquireStage, ParseStage
from litgleaner.domain.errors import BudgetExceeded, WaitingForWork
from litgleaner.ports.store import JobSpec

logger = logging.getLogger(__name__)


def _run(
    ctx: AppContext,
    stage: Stage,
    spec: JobSpec,
    reports: list[StageReport] | None = None,
) -> bool:
    report = run_stage(ctx, stage, specs=(spec,), allowed_keys=frozenset({spec.key}))
    if reports is not None:
        reports.append(report)
    job = ctx.store.jobs.get(spec.key)
    if job is not None and job.status in {"done", "dead"}:
        if job.status == "dead":
            logger.info("首次入库前置已终止 %s：%s", spec.key, job.last_error)
        return job.status == "done"
    raise WaitingForWork(f"首次入库等待本篇 {stage.name} 任务：{spec.key}", 3)


def _acquire(ctx: AppContext, paper_id: str, reports: list[StageReport] | None = None) -> bool:
    state = ctx.store.papers.get_fulltext(paper_id)
    if state is not None:
        return state.status not in {"unavailable", "failed"}
    return _run(
        ctx,
        AcquireStage(),
        JobSpec(f"acquire:{paper_id}", "acquire", {"paper_id": paper_id}),
        reports,
    )


def _parse(ctx: AppContext, paper_id: str, reports: list[StageReport] | None = None) -> bool:
    state = ctx.store.papers.get_fulltext(paper_id)
    if state is None or state.status in {"failed", "unavailable"}:
        return False
    if retry := pending_retries(ctx, "parse").get(paper_id):
        return _run(ctx, ParseStage(), retry, reports)
    if state.doc_key:
        return True
    if (key := parse_job_key(ctx, state)) is None:
        return False
    return _run(ctx, ParseStage(), JobSpec(key, "parse", {"paper_id": paper_id}), reports)


def _extract_spec(ctx: AppContext, paper_id: str, doc_key: str, producer: str) -> JobSpec:
    input_hash = extraction_input_hash(
        doc_key,
        ctx.settings.chunker,
        ctx.settings.reading_language,
        ctx.settings.assess_token_budget,
    )
    return JobSpec(
        f"extract:{paper_id}:{input_hash}:{producer}",
        "extract",
        {"paper_id": paper_id, "input_hash": input_hash, "producer": producer},
    )


def _extract(ctx: AppContext, paper_id: str, reports: list[StageReport] | None = None) -> bool:
    if ctx.store.papers.get_extraction(paper_id) is not None:
        return True
    state = ctx.store.papers.get_fulltext(paper_id)
    producer = extraction_producer_version(ctx)
    if state is None or not state.doc_key or producer is None:
        return False
    spec = pending_retries(ctx, "extract").get(paper_id) or _extract_spec(
        ctx, paper_id, state.doc_key, producer
    )
    completed = _run(ctx, ExtractStage(), spec, reports)
    return completed and ctx.store.papers.get_extraction(paper_id) is not None


def prepare_facts(
    ctx: AppContext,
    paper_id: str,
    *,
    include_extract: bool = True,
    reports: list[StageReport] | None = None,
) -> bool:
    """有可核验提取则继续；前置终止或无全文时明确返回缺证据。"""
    ready = _acquire(ctx, paper_id, reports) and _parse(ctx, paper_id, reports)
    return (ready and _extract(ctx, paper_id, reports)) if include_extract else ready


def _inbox_paper_ids(ctx: AppContext) -> tuple[str, ...]:
    held = ctx.store.surveys.held_paper_ids()
    seen: dict[str, None] = {}
    for item in ctx.store.inbox.recent(50):
        if item.status == "done" and item.paper_id and item.paper_id not in held:
            seen.setdefault(item.paper_id, None)
    return tuple(seen)


def _extract_budget_ok(ctx: AppContext) -> bool:
    try:
        ctx.llm.check_budget("extract")
    except BudgetExceeded:
        return False
    return True


def has_due_inbox_facts(ctx: AppContext) -> bool:
    now = ctx.now_iso()
    due_acquire = {job.key for job in ctx.store.jobs.due("acquire", now)}
    due_parse = {job.key for job in ctx.store.jobs.due("parse", now)}
    due_extract = {job.key for job in ctx.store.jobs.due("extract", now)}
    parse_retries = pending_retries(ctx, "parse")
    extract_retries = pending_retries(ctx, "extract")
    producer = extraction_producer_version(ctx)
    can_extract = producer is not None and _extract_budget_ok(ctx)
    for paper_id in _inbox_paper_ids(ctx):
        state = ctx.store.papers.get_fulltext(paper_id)
        if retry := parse_retries.get(paper_id):
            if retry.key in due_parse:
                return True
            continue
        if state is None:
            key = f"acquire:{paper_id}"
            if ctx.store.jobs.get(key) is None or key in due_acquire:
                return True
        elif (
            state.status == "available"
            and not state.doc_key
            and (parse_key := parse_job_key(ctx, state)) is not None
        ):
            if ctx.store.jobs.get(parse_key) is None or parse_key in due_parse:
                return True
        elif (
            can_extract
            and producer is not None
            and state.doc_key
            and ctx.store.papers.get_extraction(paper_id) is None
        ):
            extract = extract_retries.get(paper_id) or _extract_spec(
                ctx, paper_id, state.doc_key, producer
            )
            if ctx.store.jobs.get(extract.key) is None or extract.key in due_extract:
                return True
    return False


def prepare_inbox_papers(
    ctx: AppContext, *, include_extract: bool = True
) -> tuple[StageReport, ...]:
    reports: list[StageReport] = []
    for paper_id in _inbox_paper_ids(ctx):
        try:
            prepare_facts(ctx, paper_id, include_extract=include_extract, reports=reports)
        except WaitingForWork:
            continue
    return tuple(reports)
