"""修改评价指标后的两种操作：免费重算和付费重评。"""

from collections.abc import Iterable
from dataclasses import dataclass, replace

from litgleaner.application.context import AppContext
from litgleaner.application.pipeline import RunReport, run_stages
from litgleaner.application.stages.archive import write_archive
from litgleaner.application.stages.assess import assess_job, assessment_input_hash
from litgleaner.application.stages.score import ScoreStage
from litgleaner.application.topics import WorkPlan, estimate
from litgleaner.domain.errors import ConfigError
from litgleaner.domain.topic import Topic


@dataclass(frozen=True)
class _Pending:
    paper_id: str
    input_hash: str


def rescore(ctx: AppContext) -> RunReport:
    """用已有维度等级重算分数并更新归档，不产生 LLM 费用。"""
    return run_stages(ctx, ("score", "archive"))


def rescore_topics(ctx: AppContext, topics: Iterable[Topic]) -> int:
    stage = ScoreStage()
    rescored = 0
    papers: set[str] = set()
    for topic in topics:
        papers.update(ctx.store.judgments.relevant_papers(topic.id, topic.topic_hash))
        for job in stage.plan_topic(ctx, topic):
            if paper_id := stage.score_assessment(ctx, job.payload):
                papers.add(paper_id)
                rescored += 1
    for paper_id in sorted(papers):
        write_archive(ctx, paper_id)
    return rescored


def _pending_papers(ctx: AppContext, topic_id: str, since: str | None) -> tuple[_Pending, ...]:
    topic = ctx.topics[topic_id]
    semantic = ctx.rubrics[topic.rubric].semantic_hash
    pending: list[_Pending] = []
    for paper_id in ctx.store.judgments.relevant_papers(topic.id, topic.topic_hash, since):
        paper = ctx.store.papers.get(paper_id)
        state = ctx.store.papers.get_fulltext(paper_id)
        if paper is None or state is None:
            continue
        input_hash = assessment_input_hash(
            paper,
            topic,
            state,
            ctx.settings.chunker,
            reading_language=ctx.settings.reading_language,
            token_budget=ctx.settings.assess_token_budget,
        )
        keys = {
            (key.semantic_hash, key.topic_hash, key.input_hash)
            for key in ctx.store.judgments.assessment_keys(paper_id, topic.id)
        }
        if (semantic, topic.topic_hash, input_hash) not in keys:
            pending.append(_Pending(paper_id, input_hash))
    return tuple(pending)


def reassess(ctx: AppContext, topic_id: str, since: str | None, dry_run: bool) -> WorkPlan:
    """让已有论文按当前指标重新评估。先用 dry_run 看数量和估算费用。"""
    if topic_id not in ctx.topics:
        raise ConfigError(f"未找到主题：{topic_id}")
    pending = _pending_papers(ctx, topic_id, since)
    plan = WorkPlan(len(pending), estimate(ctx, "assess", len(pending)))
    if dry_run:
        return plan
    topic = ctx.topics[topic_id]
    rubric = ctx.rubrics[topic.rubric]
    now = ctx.now_iso()
    queued = sum(
        ctx.store.jobs.enqueue(assess_job(item.paper_id, topic, rubric, item.input_hash), now)
        for item in pending
    )
    return replace(plan, papers=queued)
