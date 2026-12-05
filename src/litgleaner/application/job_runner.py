"""共享任务执行器：规划入队、重试、预算和失败隔离，也支持显式任务范围。"""

import contextvars
import logging
from collections.abc import Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from litgleaner.application.activity import current_job_key
from litgleaner.application.context import AppContext
from litgleaner.application.stages.base import Stage
from litgleaner.domain.errors import (
    BudgetExceeded,
    Deferred,
    ModelConfigurationRequired,
    PermanentError,
    RateLimited,
    WaitingForWork,
)
from litgleaner.ports.store import Job, JobSpec

logger = logging.getLogger(__name__)
_ERROR_LIMIT = 500
_AUTOMATIC_PAPER_STAGES = frozenset({"triage", "acquire", "parse", "extract", "assess", "score"})


@dataclass(frozen=True)
class StageReport:
    name: str
    done: int = 0
    retried: int = 0
    dead: int = 0
    errors: tuple[str, ...] = ()
    budget_stopped: bool = False
    configuration_required: bool = False


def _deferred_too_long(ctx: AppContext, job: Job, now: datetime) -> bool:
    """推迟不计失败次数，但外部任务可能永远卡住，所以总时长要有上限。"""
    if job.first_deferred_at is None:
        return False
    started = datetime.fromisoformat(job.first_deferred_at)
    return now - started > timedelta(hours=ctx.settings.max_defer_hours)


def _bury(ctx: AppContext, stage: Stage, job: Job, message: str, now: datetime) -> tuple[bool, str]:
    try:
        with ctx.store.atomic():
            stage.on_dead(ctx, job.payload)
            ctx.store.jobs.mark_dead(job.key, message, now.isoformat())
    except Exception as error:
        logger.exception("任务 %s 的善后失败", job.key)
        later = ctx.clock() + timedelta(seconds=ctx.settings.backoff_seconds)
        ctx.store.jobs.delay_cleanup(job.key, later.isoformat(), now.isoformat())
        return False, f"善后失败：{type(error).__name__}: {error}；{message}"[:_ERROR_LIMIT]
    return True, message


def _terminal_failure(
    ctx: AppContext, stage: Stage, job: Job, message: str, now: datetime
) -> tuple[bool, str]:
    ctx.store.jobs.record_terminal_failure(job.key, message, now.isoformat())
    return _bury(ctx, stage, job, message, now)


def _fail(ctx: AppContext, stage: Stage, job: Job, error: Exception) -> tuple[bool, str]:
    """记录失败并返回（是否进入死信，错误说明）。"""
    message = f"{type(error).__name__}: {error}"[:_ERROR_LIMIT]
    attempts = job.attempts + 1
    now = ctx.clock()
    if isinstance(error, Deferred):
        if not isinstance(error, WaitingForWork) and _deferred_too_long(ctx, job, now):
            hours = ctx.settings.max_defer_hours
            return _terminal_failure(
                ctx, stage, job, f"推迟超过 {hours} 小时仍未完成：{message}", now
            )
        later = (now + timedelta(seconds=error.retry_after_seconds)).isoformat()
        with ctx.store.atomic():
            ctx.store.jobs.postpone(
                job.key,
                message,
                later,
                now.isoformat(),
                wait_source=error.source if isinstance(error, WaitingForWork) else None,
            )
            if isinstance(error, WaitingForWork):
                ctx.store.jobs.clear_external_wait(job.key)
        return False, message
    if isinstance(error, PermanentError) or attempts >= ctx.settings.max_attempts:
        return _terminal_failure(ctx, stage, job, message, now)
    delay = ctx.settings.backoff_seconds * 2 ** (attempts - 1)
    next_run = (now + timedelta(seconds=delay)).isoformat()
    ctx.store.jobs.mark_retry(job.key, message, next_run, now.isoformat())
    return False, message


def _enqueue(
    ctx: AppContext,
    stage: Stage,
    now: str,
    specs: tuple[JobSpec, ...] | None,
    held: frozenset[str],
) -> list[str]:
    try:
        for spec in stage.plan(ctx) if specs is None else specs:
            if _available(ctx, spec.payload, held):
                ctx.store.jobs.enqueue(spec, now, reopen=stage.reopen_when_planned)
    except Exception as error:
        logger.exception("阶段 %s 规划失败", stage.name)
        return [f"{stage.name} 规划失败：{type(error).__name__}: {error}"[:_ERROR_LIMIT]]
    return []


def _available(ctx: AppContext, payload: Mapping[str, Any], held: frozenset[str]) -> bool:
    if not held:
        return True
    paper_id = payload.get("paper_id")
    if paper_id is None and "assessment_id" in payload:
        assessment = ctx.store.judgments.get_assessment(payload["assessment_id"])
        paper_id = assessment.paper_id if assessment else None
    return paper_id not in held


def _clear_external_waits(
    ctx: AppContext,
    jobs: tuple[Job, ...],
    allowed_keys: frozenset[str] | None,
    held: frozenset[str],
) -> None:
    keys = tuple(
        job.key
        for job in jobs
        if job.first_deferred_at is not None
        and (allowed_keys is None or job.key in allowed_keys)
        and _available(ctx, job.payload, held)
    )
    if keys:
        with ctx.store.atomic():
            for key in keys:
                ctx.store.jobs.clear_external_wait(key)


_STOP_CONFIG, _STOP_BUDGET, _STOP_RATE = "configuration", "budget", "rate"


@dataclass
class _Tally:
    errors: list[str]
    done: int = 0
    retried: int = 0
    dead: int = 0

    def failure(self, stage: Stage, job: Job, outcome: tuple[bool, str]) -> None:
        is_dead, message = outcome
        self.dead += is_dead
        self.retried += not is_dead
        self.errors.append(f"{stage.name} [{job.key}]：{message}")


def _activity_paper(ctx: AppContext, job: Job) -> str | None:
    if isinstance(paper_id := job.payload.get("paper_id"), str):
        return paper_id
    if "assessment_id" in job.payload:
        assessment = ctx.store.judgments.get_assessment(job.payload["assessment_id"])
        return assessment.paper_id if assessment else None
    return None


def _register_activity(ctx: AppContext, stage: Stage, job: Job) -> None:
    try:
        if paper_id := _activity_paper(ctx, job):
            ctx.activity.register(
                job.key, paper_id, getattr(stage, "delegate", stage).name, ctx.now_iso()
            )
    except Exception:
        logger.exception("任务 %s 的活动登记失败", job.key)


def _attempt(ctx: AppContext, stage: Stage, job: Job) -> Exception | None:
    if job.pending_outcome is not None:
        return None
    token = current_job_key.set(job.key)
    try:
        _register_activity(ctx, stage, job)
        stage.process(ctx, job.payload)
    except Exception as error:
        return error
    finally:
        ctx.activity.clear(job.key)
        current_job_key.reset(token)
    return None


def _settle(
    ctx: AppContext, stage: Stage, job: Job, error: Exception | None, tally: _Tally
) -> str | None:
    if job.pending_outcome == "dead":
        assert job.last_error is not None
        tally.failure(stage, job, _bury(ctx, stage, job, job.last_error, ctx.clock()))
        return None
    if error is None:
        ctx.store.jobs.mark_done(job.key, ctx.now_iso())
        tally.done += 1
        return None
    if isinstance(error, ModelConfigurationRequired):
        ctx.store.jobs.clear_wait_source(job.key)
        logger.info("%s", error)
        return _STOP_CONFIG
    if isinstance(error, BudgetExceeded):
        ctx.store.jobs.clear_wait_source(job.key)
        logger.warning("%s", error)
        return _STOP_BUDGET
    logger.warning("任务失败 %s", job.key, exc_info=not isinstance(error, PermanentError))
    tally.failure(stage, job, _fail(ctx, stage, job, error))
    if isinstance(error, RateLimited):
        tally.errors.append(f"{stage.name} 触发限频或额度用完，本轮剩余任务稍后再处理")
        return _STOP_RATE
    return None


def _run_serial(
    ctx: AppContext, stage: Stage, jobs: list[Job], tally: _Tally
) -> tuple[str | None, list[Job]]:
    for index, job in enumerate(jobs):
        if stop := _settle(ctx, stage, job, _attempt(ctx, stage, job), tally):
            return stop, jobs[index:]
    return None, []


def _run_parallel(
    ctx: AppContext, stage: Stage, jobs: list[Job], workers: int, tally: _Tally
) -> tuple[str | None, list[Job]]:
    queue, stop, unfinished = iter(jobs), None, []
    with ThreadPoolExecutor(workers, thread_name_prefix=f"stage-{stage.name}") as pool:
        running: dict[Future[Exception | None], Job] = {}

        def submit() -> None:
            if (job := next(queue, None)) is not None:
                future = pool.submit(contextvars.copy_context().run, _attempt, ctx, stage, job)
                running[future] = job

        for _ in range(workers):
            submit()
        while running:
            finished, _ = wait(running, return_when=FIRST_COMPLETED)
            for future in finished:
                job = running.pop(future)
                if signal := _settle(ctx, stage, job, future.result(), tally):
                    stop = stop or signal
                    unfinished += [job] if signal != _STOP_RATE else []
                if stop is None:
                    submit()
    return stop, [*unfinished, *queue]


def run_stage(
    ctx: AppContext,
    stage: Stage,
    *,
    specs: tuple[JobSpec, ...] | None = None,
    allowed_keys: frozenset[str] | None = None,
) -> StageReport:
    """默认执行整个阶段；显式 specs 跳过全局规划，allowed_keys 限制执行范围。"""
    now = ctx.now_iso()
    held = (
        ctx.store.surveys.held_paper_ids() if stage.name in _AUTOMATIC_PAPER_STAGES else frozenset()
    )
    tally = _Tally(_enqueue(ctx, stage, now, specs, held))
    jobs = [
        job
        for job in ctx.store.jobs.due(stage.name, now)
        if (allowed_keys is None or job.key in allowed_keys) and _available(ctx, job.payload, held)
    ]
    workers = ctx.settings.job_concurrency if stage.concurrent else 1
    if workers > 1 and len(jobs) > 1:
        stop, rest = _run_parallel(ctx, stage, jobs, min(workers, len(jobs)), tally)
    else:
        stop, rest = _run_serial(ctx, stage, jobs, tally)
    if stop in {_STOP_CONFIG, _STOP_BUDGET}:
        _clear_external_waits(ctx, tuple(rest), allowed_keys, held)
    return StageReport(
        stage.name,
        tally.done,
        tally.retried,
        tally.dead,
        tuple(tally.errors),
        budget_stopped=stop == _STOP_BUDGET,
        configuration_required=stop == _STOP_CONFIG,
    )
