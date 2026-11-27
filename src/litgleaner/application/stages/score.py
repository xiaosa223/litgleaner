"""算分阶段：纯本地计算，权重变化后重新运行即可，不产生 LLM 费用。"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

from litgleaner.application.context import AppContext
from litgleaner.application.stages.base import Stage
from litgleaner.application.topics import active_topics
from litgleaner.domain.bibliometrics import BibliometricResult, evaluate_bibliometrics
from litgleaner.domain.identity import Alias
from litgleaner.domain.rubric import Rubric, ScoreResult, compute_score
from litgleaner.domain.topic import Topic
from litgleaner.domain.venues import VenueCatalog
from litgleaner.ports.citation import CitationRepo
from litgleaner.ports.store import Assessment, JobSpec, JudgmentRepo, PaperRepo


@dataclass(frozen=True)
class ScoringInputs:
    papers: PaperRepo
    judgments: JudgmentRepo
    citations: CitationRepo
    venue_catalog: VenueCatalog
    timezone: ZoneInfo
    today: Callable[[], date]
    preprint_alias: Callable[[Alias], bool]


def _topic_citations(inputs: ScoringInputs, assessment: Assessment) -> int:
    citing = {item.citing_paper_id for item in inputs.citations.incoming(assessment.paper_id)}
    scope = (assessment.topic_id, assessment.topic_hash)
    return sum(scope in inputs.judgments.relevant_topics(paper_id) for paper_id in citing)


def _bibliometrics(
    inputs: ScoringInputs, rubric: Rubric, assessment: Assessment
) -> BibliometricResult:
    config = rubric.bibliometrics
    if config is None or not config.affects_policy:
        return BibliometricResult()
    paper = inputs.papers.get(assessment.paper_id)
    if paper is None:
        raise ValueError(f"论文不存在：{assessment.paper_id}")
    reference = (
        datetime.fromisoformat(assessment.created_at).astimezone(inputs.timezone).date()
        if assessment.created_at
        else inputs.today()
    )
    citation = config.citation_impact
    count = (
        _topic_citations(inputs, assessment)
        if (citation.enabled and citation.use_topic_citations) or citation.min_citations_after_years
        else 0
    )
    aliases = inputs.papers.aliases_of(paper.id) if config.venue_impact.uses_catalog else ()
    return evaluate_bibliometrics(
        config,
        paper,
        inputs.venue_catalog,
        levels_max=rubric.levels.max,
        reference_date=reference,
        topic_citations=count,
        has_non_journal_preprint_alias=any(inputs.preprint_alias(alias) for alias in aliases),
    )


def score_for(ctx: AppContext, rubric: Rubric, assessment: Assessment) -> ScoreResult:
    inputs = ScoringInputs(
        ctx.store.papers,
        ctx.store.judgments,
        ctx.store.citations,
        ctx.venue_catalog,
        ctx.settings.timezone,
        ctx.today,
        ctx.preprint_alias,
    )
    return score_assessment(inputs, rubric, assessment)


def score_assessment(inputs: ScoringInputs, rubric: Rubric, assessment: Assessment) -> ScoreResult:
    bib = _bibliometrics(inputs, rubric, assessment)
    return compute_score(
        rubric,
        assessment.levels,
        fulltext_used=assessment.fulltext_used,
        triggered_exclusions=assessment.evidence.get("_exclusions", ()),
        bibliometric_weights_levels=bib.weights_levels,
        objective_gated=bib.objective_gated,
    )


class ScoreStage(Stage):
    name = "score"

    def plan(self, ctx: AppContext) -> Iterable[JobSpec]:
        for topic in active_topics(ctx).values():
            yield from self.plan_topic(ctx, topic)

    def plan_topic(self, ctx: AppContext, topic: Topic) -> Iterable[JobSpec]:
        rubric = ctx.rubrics[topic.rubric]
        policy = ctx.rubric_policy_hash(rubric)
        for assessment_id in ctx.store.judgments.unscored_assessments(
            topic.id, rubric.semantic_hash, policy
        ):
            yield JobSpec(
                key=f"score:{assessment_id}:{policy}",
                stage=self.name,
                payload={"assessment_id": assessment_id, "topic_id": topic.id},
            )

    def process(self, ctx: AppContext, payload: Mapping[str, Any]) -> None:
        self.score_assessment(ctx, payload)

    def score_assessment(self, ctx: AppContext, payload: Mapping[str, Any]) -> str | None:
        assessment = ctx.store.judgments.get_assessment(payload["assessment_id"])
        if assessment is None:
            raise ValueError(f"评估不存在：{payload['assessment_id']}")
        topic = ctx.topics.get(assessment.topic_id)
        if topic is None or topic.id != payload["topic_id"]:
            return None
        rubric = ctx.rubrics[topic.rubric]
        if assessment.semantic_hash != rubric.semantic_hash:
            return None
        result = score_for(ctx, rubric, assessment)
        ctx.store.judgments.save_score(
            assessment.id, ctx.rubric_policy_hash(rubric), result, ctx.now_iso()
        )
        return assessment.paper_id
