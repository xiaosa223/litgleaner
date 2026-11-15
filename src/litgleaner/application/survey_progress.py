"""进行中调研的阶段进度：只读任务计数和并发配置，不调用模型、不联网。"""

from dataclasses import dataclass

from litgleaner.application.context import AppContext
from litgleaner.application.stages.base import Stage
from litgleaner.application.survey_jobs import CHILD_STAGES, child_prefix
from litgleaner.domain.survey import SurveyPreview, SurveyRound


@dataclass(frozen=True)
class StageProgress:
    name: str
    done: int
    pending: int
    dead: int
    workers: int


@dataclass(frozen=True)
class SurveyProgress:
    iteration: int
    rounds: int
    candidates: int
    collected: bool
    stages: tuple[StageProgress, ...]


def _stage_progress(
    ctx: AppContext, run_id: str, iteration: int, stage: type[Stage]
) -> StageProgress:
    counts = ctx.store.jobs.count_by_prefix(child_prefix(run_id, iteration, stage.name))
    return StageProgress(
        stage.name,
        counts.get("done", 0),
        counts.get("pending", 0),
        counts.get("dead", 0),
        ctx.settings.job_concurrency if stage.concurrent else 1,
    )


def survey_progress(
    ctx: AppContext, plan: SurveyPreview, run_id: str, finished: tuple[SurveyRound, ...]
) -> SurveyProgress | None:
    total, iteration = plan.settings.rounds, len(finished) + 1
    if iteration > total or any(item.cancelled for item in finished):
        return None
    work = ctx.store.surveys.get_work(run_id, iteration)
    initial_candidates = len(plan.candidates) if iteration == 1 else 0
    return SurveyProgress(
        iteration=iteration,
        rounds=total,
        candidates=len(work.paper_ids) if work is not None else initial_candidates,
        collected=work is not None,
        stages=tuple(_stage_progress(ctx, run_id, iteration, stage) for stage in CHILD_STAGES),
    )
