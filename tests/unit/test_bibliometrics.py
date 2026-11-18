from dataclasses import replace
from datetime import date, timedelta

import pytest

from litgleaner.domain.bibliometrics import evaluate_bibliometrics
from litgleaner.domain.paper import Paper
from litgleaner.domain.rubric import BibliometricsConfig, CitationImpactRule, VenueImpactRule
from litgleaner.domain.venues import VenueCatalog, VenueEntry

NOW = date(2026, 11, 18)
PAPER = Paper("p", "Paper", "paper", None, (), "Example", None, None, NOW.isoformat())


@pytest.mark.parametrize(
    ("tier", "impact", "level"),
    [
        ("CCF-A", 0.8, 5),
        ("中科院二区", 12, 4),
        ("3区", None, 3),
        ("q4", None, 2),
        ("A*", None, 5),
        (None, 10, 5),
        (None, 5, 4),
        (None, 2, 3),
        (None, 1, 2),
        (None, 0.9, 1),
        (None, None, None),
    ],
)
def test_venue_tier_precedes_impact_and_scales(tier, impact, level):
    catalog = VenueCatalog(entries=(VenueEntry(name="Example", tier=tier, impact_factor=impact),))
    config = BibliometricsConfig(venue_impact=VenueImpactRule(enabled=True, weight=12))
    result = evaluate_bibliometrics(config, PAPER, catalog, levels_max=10, reference_date=NOW)
    assert result.weights_levels == ((12, level * 2 if level is not None else None),)
    assert not result.objective_gated


@pytest.mark.parametrize(
    ("policy", "level", "gated"),
    [("exempt", None, False), ("baseline", 2, False), ("reject", None, True)],
)
@pytest.mark.parametrize("publication_types", [(), ("posted-content",), ("preprint",)])
def test_preprint_policy(policy, level, gated, publication_types):
    config = BibliometricsConfig(
        venue_impact=VenueImpactRule(
            enabled=True, weight=20, preprint_policy=policy, min_impact_factor=5
        )
    )
    result = evaluate_bibliometrics(
        config,
        replace(PAPER, publication_types=publication_types),
        VenueCatalog(),
        levels_max=5,
        reference_date=NOW,
        has_non_journal_preprint_alias=not publication_types,
    )
    assert result.weights_levels == ((20, level),)
    assert result.objective_gated is gated


def test_catalog_match_prevents_alias_only_preprint_and_applies_disabled_weight_gates():
    config = BibliometricsConfig(
        venue_impact=VenueImpactRule(
            min_impact_factor=2, allowed_tiers=("q1",), preprint_policy="reject"
        )
    )
    for impact, tier, gated in ((2, "Q1", False), (1.9, "Q1", True), (5, "Q2", True)):
        catalog = VenueCatalog(
            entries=(VenueEntry(name="Example", tier=tier, impact_factor=impact),)
        )
        result = evaluate_bibliometrics(
            config,
            PAPER,
            catalog,
            levels_max=5,
            reference_date=NOW,
            has_non_journal_preprint_alias=True,
        )
        assert result.weights_levels == ()
        assert result.objective_gated is gated


@pytest.mark.parametrize(
    ("age", "count", "topic", "boost", "level", "gated"),
    [
        (730, 18, 0, True, 3, False),
        (365, 18, 0, True, 4, False),
        (730, 18, 1, True, 4, False),
        (730, 18, 1, False, 3, False),
        (180, 0, 0, True, None, False),
        (181, 0, 0, True, 0, False),
        (10, 25, 0, True, 5, False),
        (730, 2, 0, True, 1, True),
        (730, 2, 1, False, 1, False),
        (730, None, 0, True, None, False),
    ],
)
def test_citation_level_and_gate(age, count, topic, boost, *, level, gated):
    paper = replace(
        PAPER, published_at=(NOW - timedelta(days=age)).isoformat(), citation_count=count
    )
    config = BibliometricsConfig(
        citation_impact=CitationImpactRule(
            enabled=True, weight=15, use_topic_citations=boost, min_citations_after_years=(2, 3)
        )
    )
    result = evaluate_bibliometrics(
        config, paper, VenueCatalog(), levels_max=5, reference_date=NOW, topic_citations=topic
    )
    assert result.weights_levels == ((15, level),)
    assert result.objective_gated is gated
