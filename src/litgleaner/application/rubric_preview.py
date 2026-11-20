from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from litgleaner.application import corrections, rubric_settings
from litgleaner.application.context import AppContext
from litgleaner.application.reading_route import _score, topic_snapshot
from litgleaner.application.stages.score import score_for
from litgleaner.domain.rubric import Rubric, ScoreResult
from litgleaner.ports.rubric_settings import RubricUpdateBody
from litgleaner.ports.store import Assessment, ScoredAssessment


@dataclass(frozen=True)
class PreviewRow:
    paper_id: str
    title: str
    before_rank: int
    after_rank: int
    before_score: int
    after_score: int
    before_tier: str
    after_tier: str
    changed_levels: dict[str, int]


@dataclass(frozen=True)
class TierCount:
    tier: str
    before: int
    after: int


@dataclass(frozen=True)
class RankingPreview:
    state: Literal["ready", "reassessment_required"]
    comparable: int
    missing: int
    rows: tuple[PreviewRow, ...] = ()
    changed_total: int = 0
    tier_counts: tuple[TierCount, ...] = ()


TOP = 5
ROW_LIMIT = 40


def changed_keys(
    before: list[str],
    after: list[str],
    tiers_before: Mapping[str, str],
    tiers_after: Mapping[str, str],
    *,
    top: int,
) -> list[str]:
    old = {key: rank for rank, key in enumerate(before)}
    return [
        key
        for rank, key in enumerate(after)
        if rank < top or old[key] < top or old[key] != rank or tiers_before[key] != tiers_after[key]
    ]


def tier_counts(
    order: list[str], before: Mapping[str, str], after: Mapping[str, str]
) -> list[dict[str, int | str]]:
    return [
        {
            "tier": tier,
            "before": sum(1 for value in before.values() if value == tier),
            "after": sum(1 for value in after.values() if value == tier),
        }
        for tier in order
    ]


def _ordered(scores: Mapping[str, ScoreResult | ScoredAssessment]) -> list[str]:
    return sorted(scores, key=lambda key: (-scores[key].score, key))


def _changed_levels(before: Rubric, after: Rubric, assessment: Assessment) -> dict[str, int]:
    weights = {dim.key: dim.weight for dim in before.dimensions}
    return {
        dim.label: level
        for dim in after.dimensions
        if dim.weight != weights[dim.key] and (level := assessment.levels.get(dim.key)) is not None
    }


def preview(ctx: AppContext, topic_id: str, body: RubricUpdateBody) -> RankingPreview:
    change = rubric_settings.prepare_change(ctx, topic_id, body)
    topic = ctx.topics[topic_id]
    before, after = ctx.rubrics[topic.rubric], change.rubric
    if change.semantic_changed:
        relevant = ctx.store.judgments.relevant_papers(topic_id, topic.topic_hash)
        return RankingPreview("reassessment_required", 0, len(relevant))
    snapshot = topic_snapshot(ctx, topic)
    baseline: dict[str, ScoredAssessment] = {}
    adjusted: dict[str, ScoreResult | ScoredAssessment] = {}
    for paper in snapshot.papers:
        key = paper.id
        current = _score(ctx, topic, paper, snapshot.fulltexts.get(key), snapshot.scores.get(key))
        if current is None or not _levels_available(before, current.assessment):
            continue
        baseline[key] = current
        adjusted[key] = (
            score_for(ctx, after, current.assessment) if change.policy_changed else current
        )
    return _result(
        ctx, before, after, baseline=baseline, adjusted=adjusted, total=len(snapshot.papers)
    )


def _result(
    ctx: AppContext,
    before: Rubric,
    after: Rubric,
    *,
    baseline: Mapping[str, ScoredAssessment],
    adjusted: Mapping[str, ScoreResult | ScoredAssessment],
    total: int,
) -> RankingPreview:
    old_order, new_order = _ordered(baseline), _ordered(adjusted)
    old_tiers = {key: item.tier for key, item in baseline.items()}
    new_tiers = {key: item.tier for key, item in adjusted.items()}
    keys = changed_keys(old_order, new_order, old_tiers, new_tiers, top=TOP)
    ranks = {key: rank for rank, key in enumerate(old_order, 1)}
    new_ranks = {key: rank for rank, key in enumerate(new_order, 1)}
    titles = corrections.titles(ctx, keys[:ROW_LIMIT])
    rows = tuple(
        PreviewRow(
            key,
            titles[key],
            ranks[key],
            new_ranks[key],
            baseline[key].score,
            adjusted[key].score,
            baseline[key].tier,
            adjusted[key].tier,
            _changed_levels(before, after, baseline[key].assessment),
        )
        for key in keys[:ROW_LIMIT]
    )
    counts = tuple(
        TierCount(str(item["tier"]), int(item["before"]), int(item["after"]))
        for item in tier_counts([tier.key for tier in after.tiers], old_tiers, new_tiers)
    )
    return RankingPreview("ready", len(baseline), total - len(baseline), rows, len(keys), counts)


def _levels_available(rubric: Rubric, item: Assessment) -> bool:
    return set(item.levels) == {dim.key for dim in rubric.dimensions} and all(
        level is None or 0 <= level <= rubric.levels.max for level in item.levels.values()
    )
