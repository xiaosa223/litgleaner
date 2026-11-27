from dataclasses import replace
from datetime import date
from unittest.mock import Mock
from zoneinfo import ZoneInfo

from litgleaner.application.rubric_calibration import CalibrationSample, evaluate
from litgleaner.application.stages.score import ScoringInputs
from litgleaner.domain.rubric import Rubric
from litgleaner.domain.venues import VenueCatalog
from litgleaner.ports.store import Assessment


def _rubric():
    return Rubric.model_validate(
        {
            "id": "test",
            "metric": {"key": "value", "label": "Value", "range": [0, 100]},
            "levels": {"min": 0, "max": 5},
            "dimensions": [
                {
                    "key": "fit",
                    "label": "Fit",
                    "weight": 50,
                    "requires_fulltext": False,
                    "question": "Fit?",
                    "anchors": {},
                },
                {
                    "key": "quality",
                    "label": "Quality",
                    "weight": 50,
                    "requires_fulltext": True,
                    "question": "Quality?",
                    "anchors": {},
                },
            ],
            "gates": [{"dimension": "fit", "min_level": 2}],
            "tiers": [
                {"key": "must_read", "label": "Read", "min_score": 80},
                {"key": "drop", "label": "Drop", "min_score": 0},
            ],
            "provisional": {"tier": "needs_fulltext", "min_score": 60},
        }
    )


def _inputs():
    return ScoringInputs(
        Mock(),
        Mock(),
        Mock(),
        VenueCatalog(),
        ZoneInfo("UTC"),
        lambda: date(2026, 1, 1),
        lambda _alias: False,
    )


def _assessment(paper_id, levels, *, fulltext=True):
    return Assessment(
        id=1,
        paper_id=paper_id,
        topic_id="topic",
        topic_hash="hash",
        semantic_hash="semantic",
        input_hash="input",
        levels=levels,
        evidence={},
        fulltext_used=fulltext,
        created_at="2026-01-01T00:00:00+00:00",
    )


def test_calibration_handles_gates_provisional_unknown_and_missing_seeds():
    rubric = _rubric()
    sample = CalibrationSample(
        (
            _assessment("read", {"fit": 4, "quality": 4}),
            _assessment("gated", {"fit": 1, "quality": 5}),
            _assessment("abstract", {"fit": 4, "quality": None}, fulltext=False),
            _assessment("unknown", {"fit": None, "quality": None}),
        ),
        {"read": True, "gated": True, "not_assessed": True, "unrelated": False},
        {"read": "save", "gated": "dismiss", "abstract": "read", "not_assessed": "save"},
        {"10.123/a": "read", "10.123/b": "not_assessed", "10.123/c": None},
    )
    result = evaluate("topic", rubric, sample, _inputs())
    assert result["tier_distribution"] == {"must_read": 1, "drop": 2, "needs_fulltext": 1}
    assert result["score_distribution"] == {0: 1, 60: 1, 80: 2}
    assert result["feedback_alignment"] == {
        "actions": {"dismiss": 1, "read": 1, "save": 2},
        "scored": 3,
        "aligned": 3,
        "rate": 1,
    }
    coverage = result["coverage"]
    assert coverage["triage_relevant"] == 3
    assert coverage["triage_relevant_scored"] == 2
    assert coverage["seeds_found"] == 2 and coverage["seeds_scored"] == 1
    boundaries = {case["paper_id"]: case for case in result["boundary_cases"]}
    assert boundaries["read"]["distance"] == 0
    assert boundaries["abstract"]["boundary_tier"] == "needs_fulltext"
    assert boundaries["gated"]["gated"] is True
    changed = replace(sample, feedback={"read": "dismiss"})
    assert evaluate("topic", rubric, changed, _inputs())["feedback_alignment"]["rate"] == 0


def test_empty_calibration_does_not_invent_alignment():
    result = evaluate("topic", _rubric(), CalibrationSample((), {}, {}, {}), _inputs())
    assert result["feedback_alignment"]["rate"] is None
    assert result["score_distribution"] == {}
    assert result["boundary_cases"] == []
