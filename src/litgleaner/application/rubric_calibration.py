"""Calculate calibration metrics without modifying stored assessments."""

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass

from litgleaner.application.stages.score import ScoringInputs, score_assessment
from litgleaner.domain.rubric import Rubric, ScoreResult
from litgleaner.ports.store import Assessment


@dataclass(frozen=True)
class CalibrationSample:
    assessments: tuple[Assessment, ...]
    triage: Mapping[str, bool]
    feedback: Mapping[str, str]
    seeds: Mapping[str, str | None]


def _boundaries(rubric: Rubric, scores: Mapping[str, ScoreResult]) -> list[dict[str, object]]:
    cases = []
    regular = {tier.key: tier.min_score for tier in rubric.tiers if tier.min_score > 0}
    for paper_id, score in scores.items():
        thresholds = (
            {rubric.provisional.tier: rubric.provisional.min_score}
            if score.provisional
            else regular
        )
        if thresholds:
            tier = min(thresholds, key=lambda key: (abs(score.score - thresholds[key]), key))
            cases.append((abs(score.score - thresholds[tier]), paper_id, tier, thresholds[tier]))
    return [
        {
            "paper_id": paper_id,
            "score": scores[paper_id].score,
            "tier": scores[paper_id].tier,
            "boundary_tier": tier,
            "threshold": threshold,
            "distance": distance,
            "gated": scores[paper_id].gated,
        }
        for distance, paper_id, tier, threshold in sorted(cases)[:10]
    ]


def _alignment(
    rubric: Rubric, scores: Mapping[str, ScoreResult], feedback: Mapping[str, str]
) -> dict[str, object]:
    actions = Counter(feedback.values())
    matched = [
        (scores[paper_id].tier != rubric.fallback_tier) == (action != "dismiss")
        for paper_id, action in feedback.items()
        if paper_id in scores
    ]
    return {
        "actions": dict(sorted(actions.items())),
        "scored": len(matched),
        "aligned": sum(matched),
        "rate": sum(matched) / len(matched) if matched else None,
    }


def _coverage(sample: CalibrationSample, scores: Mapping[str, ScoreResult]) -> dict[str, object]:
    relevant = {paper_id for paper_id, yes in sample.triage.items() if yes}
    return {
        "triaged": len(sample.triage),
        "triage_relevant": len(relevant),
        "triage_relevant_scored": len(relevant & scores.keys()),
        "assessed": len(scores),
        "seed_count": len(sample.seeds),
        "seeds_found": sum(paper_id is not None for paper_id in sample.seeds.values()),
        "seeds_scored": sum(paper_id in scores for paper_id in sample.seeds.values() if paper_id),
        "seeds": [
            {
                "doi": doi,
                "paper_id": paper_id,
                "tier": scores[paper_id].tier
                if paper_id is not None and paper_id in scores
                else None,
            }
            for doi, paper_id in sorted(sample.seeds.items())
        ],
    }


def evaluate(
    topic_id: str, rubric: Rubric, sample: CalibrationSample, inputs: ScoringInputs
) -> dict[str, object]:
    scores = {
        assessment.paper_id: score_assessment(inputs, rubric, assessment)
        for assessment in sample.assessments
    }
    counts = Counter(score.tier for score in scores.values())
    return {
        "topic_id": topic_id,
        "rubric_id": rubric.id,
        "policy_hash": rubric.effective_policy_hash(inputs.venue_catalog.catalog_hash),
        "weights": {dim.key: dim.weight for dim in rubric.dimensions},
        "score_distribution": dict(
            sorted(Counter(score.score for score in scores.values()).items())
        ),
        "tier_distribution": {
            key: counts[key]
            for key in (*[tier.key for tier in rubric.tiers], rubric.provisional.tier)
        },
        "coverage": _coverage(sample, scores),
        "feedback_alignment": _alignment(rubric, scores, sample.feedback),
        "boundary_cases": _boundaries(rubric, scores),
    }
