from collections.abc import Iterable, Mapping
from typing import Any, cast

from litgleaner.application import principle
from litgleaner.application.context import AppContext
from litgleaner.application.guide import job_state
from litgleaner.application.stages.base import Stage
from litgleaner.domain.errors import (
    BudgetExceeded,
    InvalidRequest,
    PermanentError,
    TaskBudgetExceeded,
)
from litgleaner.ports.store import JobSpec

_CANCELLED = "Cancelled: principle"
_MODES: tuple[principle.PrincipleMode, ...] = ("code", "image_gif")


def _key(paper_id: str, fingerprint: str, mode: principle.PrincipleMode) -> str:
    return f"principle:{paper_id}:{fingerprint}:{mode}"


def _state(ctx: AppContext, paper_id: str, fingerprint: str, mode: principle.PrincipleMode) -> str:
    key = _key(paper_id, fingerprint, mode)
    job = ctx.store.jobs.get(key)
    if job is not None and job.status == "dead" and job.last_error == _CANCELLED:
        return "cancelled"
    if any(activity.key == key for activity in ctx.activity.snapshot()):
        return "running"
    state = job_state(ctx, key, principle.TASK)
    if mode == "image_gif" and state in {"queued", "retrying"}:
        try:
            ctx.llm.check_budget(
                principle.TASK, additional_cost=_image_estimate(ctx, paper_id, fingerprint)
            )
        except (BudgetExceeded, TaskBudgetExceeded):
            return "budget_exceeded"
        except InvalidRequest:
            return "configuration_required"
    return state


def view(ctx: AppContext, paper_id: str) -> dict[str, Any]:
    result = principle.view(ctx, paper_id)
    fingerprint = result["plan_hash"]
    return {
        **result,
        "jobs": {
            mode: "ready" if result["results"][mode] else _state(ctx, paper_id, fingerprint, mode)
            for mode in _MODES
        },
    }


def _image_estimate(ctx: AppContext, paper_id: str, fingerprint: str) -> float:
    _, price = principle.image_price(ctx)
    story = ctx.store.principles.get(paper_id, fingerprint, "code")
    return price * (len(story.steps) if story else principle.MAX_STEPS)


def _validate(
    ctx: AppContext, paper_id: str, fingerprint: str, mode: principle.PrincipleMode
) -> None:
    if not principle.enabled(ctx):
        raise InvalidRequest("请先启用原理讲解")
    ctx.llm.require_route(principle.TASK)
    if principle.plan_hash(ctx, paper_id) != fingerprint:
        raise InvalidRequest("原文或模型设置已变化，请重新确认")
    if mode == "image_gif":
        principle.image_price(ctx)


def queue(
    ctx: AppContext, paper_id: str, fingerprint: str, mode: principle.PrincipleMode
) -> dict[str, Any]:
    _validate(ctx, paper_id, fingerprint, mode)
    if principle.available_result(ctx, paper_id, fingerprint, mode) is None:
        estimate = _image_estimate(ctx, paper_id, fingerprint) if mode == "image_gif" else 0.0
        ctx.llm.check_budget(principle.TASK, additional_cost=estimate)
        payload = {"paper_id": paper_id, "fingerprint": fingerprint, "mode": mode}
        spec = JobSpec(_key(paper_id, fingerprint, mode), principle.TASK, payload)
        if not ctx.store.jobs.enqueue(spec, ctx.now_iso(), reopen=True):
            ctx.store.jobs.reopen_dead(spec.key, ctx.now_iso())
    return view(ctx, paper_id)


def cancel(ctx: AppContext, paper_id: str, fingerprint: str, mode: principle.PrincipleMode) -> None:
    key = _key(paper_id, fingerprint, mode)
    if (job := ctx.store.jobs.get(key)) is not None and job.status == "pending":
        ctx.store.jobs.mark_dead(key, _CANCELLED, ctx.now_iso())


class PrincipleStage(Stage):
    name = principle.TASK

    def plan(self, ctx: AppContext) -> Iterable[JobSpec]:
        return ()

    def process(self, ctx: AppContext, payload: Mapping[str, Any]) -> None:
        paper_id, fingerprint = str(payload["paper_id"]), str(payload["fingerprint"])
        mode = cast(principle.PrincipleMode, payload["mode"])
        try:
            _validate(ctx, paper_id, fingerprint, mode)
        except InvalidRequest as error:
            raise PermanentError(str(error)) from error
        principle.generate(ctx, paper_id, fingerprint, mode)
