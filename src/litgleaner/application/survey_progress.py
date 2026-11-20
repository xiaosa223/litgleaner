"""进行中调研的阶段计数、逐篇状态与全文等待，只读本地事实。"""

from dataclasses import dataclass, field, replace

from litgleaner.application.context import AppContext
from litgleaner.application.stages.base import Stage
from litgleaner.application.survey_jobs import CHILD_STAGES, child_prefix
from litgleaner.application.survey_papers import Attention, FulltextCount, PaperProgress, summarize
from litgleaner.application.survey_venues import VenueSummary, paper_venues, summarize_venues
from litgleaner.domain.identity import normalize_doi
from litgleaner.domain.survey import SurveyPreview, SurveyRound
from litgleaner.domain.topic import TopicQuery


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
    papers: tuple[PaperProgress, ...] = ()
    fulltext: tuple[FulltextCount, ...] = ()
    attention: tuple[Attention, ...] = ()
    venues: VenueSummary = field(default_factory=VenueSummary)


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
    papers: tuple[PaperProgress, ...] = ()
    fulltext: tuple[FulltextCount, ...] = ()
    attention: tuple[Attention, ...] = ()
    venues = VenueSummary()
    if work is not None:
        topic = ctx.topics.get(work.topic_id)
        rubric = ctx.rubrics.get(topic.rubric) if topic else None
        facts = ctx.store.surveys.progress_facts(
            work.paper_ids,
            work.topic_id,
            work.topic_hash,
            anchor_dois=tuple(
                normalized
                for value in (topic.seeds.anchor_dois if topic else ())
                if (normalized := normalize_doi(value))
            ),
            semantic_hash=rubric.semantic_hash if rubric else "",
            policy_hash=ctx.rubric_policy_hash(rubric) if rubric else "",
        )
        prefix = child_prefix(run_id, iteration)
        jobs = ctx.store.jobs.list_by_prefix(prefix)
        active = tuple(a for a in ctx.activity.snapshot() if a.key.startswith(prefix))
        papers, fulltext, attention = summarize(
            facts, jobs, active, topic.query if topic else TopicQuery()
        )
        placed = paper_venues(facts, ctx.venue_catalog, ctx.preprint_alias)
        papers = tuple(replace(row, publication=placed[row.paper_id].venue) for row in papers)
        venues = summarize_venues(placed)
    return SurveyProgress(
        iteration=iteration,
        rounds=total,
        candidates=len(work.paper_ids) if work is not None else initial_candidates,
        collected=work is not None,
        papers=papers,
        fulltext=fulltext,
        attention=attention,
        venues=venues,
        stages=tuple(_stage_progress(ctx, run_id, iteration, stage) for stage in CHILD_STAGES),
    )
