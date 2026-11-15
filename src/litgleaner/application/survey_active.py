"""进行中的调研：首页按课题显示调研状态用（ADR 0015 决定 7）；只读任务表，不调用模型、不联网。"""

from dataclasses import dataclass

from litgleaner.application.context import AppContext


@dataclass(frozen=True)
class ActiveSurvey:
    topic_id: str
    run_id: str


def active_surveys(ctx: AppContext) -> tuple[ActiveSurvey, ...]:
    """排队或进行中的调研任务，每个课题至多一条（同一课题有多条时取最新的运行）。"""
    latest: dict[str, str] = {}
    for job in ctx.store.jobs.list_by_status("pending"):
        if job.stage != "survey":
            continue
        run_id, plan_id = job.payload.get("run_id"), job.payload.get("plan_id")
        plan = ctx.store.surveys.preview(str(plan_id)) if plan_id else None
        if plan is None or not run_id:
            continue
        # 运行编号是 ULID，字典序即时间序
        if str(run_id) > latest.get(plan.topic_id, ""):
            latest[plan.topic_id] = str(run_id)
    return tuple(ActiveSurvey(topic, run) for topic, run in sorted(latest.items()))
