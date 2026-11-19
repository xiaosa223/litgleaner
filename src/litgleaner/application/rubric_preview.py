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
class RankingPreview:
    state: Literal["ready", "reassessment_required"]
    comparable: int
    missing: int
    rows: tuple[PreviewRow, ...] = ()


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
    ranks = {key: rank for rank, key in enumerate(_ordered(baseline), 1)}
    shortlist = _ordered(adjusted)[:5]
    titles = corrections.titles(ctx, shortlist)
    rows = []
    for rank, key in enumerate(shortlist, 1):
        original, revised = baseline[key], adjusted[key]
        rows.append(
            PreviewRow(
                key,
                titles[key],
                ranks[key],
                rank,
                original.score,
                revised.score,
                original.tier,
                revised.tier,
                _changed_levels(before, after, original.assessment),
            )
        )
    return RankingPreview("ready", len(baseline), len(snapshot.papers) - len(baseline), tuple(rows))


def _levels_available(rubric: Rubric, item: Assessment) -> bool:
    return set(item.levels) == {dim.key for dim in rubric.dimensions} and all(
        level is None or 0 <= level <= rubric.levels.max for level in item.levels.values()
    )
