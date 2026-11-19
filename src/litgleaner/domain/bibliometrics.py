import unicodedata
from dataclasses import dataclass
from datetime import date

from litgleaner.domain.paper import Paper
from litgleaner.domain.rubric_rules import BibliometricsConfig, CitationImpactRule, VenueImpactRule
from litgleaner.domain.venues import VenueCatalog

_TIER_LEVELS = {
    tier.casefold(): level
    for level, tiers in (
        (5, ("CCF-A", "中科院一区", "1区", "Q1", "A*")),
        (4, ("CCF-B", "中科院二区", "2区", "Q2")),
        (3, ("CCF-C", "中科院三区", "3区", "Q3")),
        (2, ("中科院四区", "4区", "Q4")),
    )
    for tier in tiers
}
_YEAR_DAYS = 365
_CITATION_RATE_LEVELS = (1, 3, 5, 10, 25)


@dataclass(frozen=True)
class BibliometricResult:
    weights_levels: tuple[tuple[int, int | None], ...] = ()
    objective_gated: bool = False


def _tier_key(value: str | None) -> str:
    return unicodedata.normalize("NFKC", value or "").strip().casefold()


def _venue_level(tier: str, impact: float | None) -> int | None:
    if (level := _TIER_LEVELS.get(tier)) is not None:
        return level
    if impact is None:
        return None
    return 1 + sum(impact >= threshold for threshold in (1, 2, 5, 10))


def _venue_impact(
    paper: Paper, rule: VenueImpactRule, catalog: VenueCatalog, has_non_journal_preprint_alias: bool
) -> tuple[int | None, bool]:
    if not rule.uses_catalog:
        return None, False
    entry = catalog.match(paper.issn, paper.venue)
    types = {value.strip().casefold() for value in paper.publication_types}
    preprint = bool(types & {"preprint", "posted-content"}) or (
        paper.issn is None and entry is None and has_non_journal_preprint_alias
    )
    if preprint:
        return (2 if rule.preprint_policy == "baseline" else None), rule.preprint_policy == "reject"
    impact_value = entry.latest_value("impact_factor") if entry else None
    impact = impact_value if isinstance(impact_value, (int, float)) else None
    tier_value = entry.latest_value("tier") if entry else None
    tier = _tier_key(tier_value if isinstance(tier_value, str) else None)
    fails_impact = rule.min_impact_factor is not None and (
        impact is None or impact < rule.min_impact_factor
    )
    fails_tier = bool(rule.allowed_tiers) and tier not in {_tier_key(t) for t in rule.allowed_tiers}
    return _venue_level(tier, impact), fails_impact or fails_tier


def _citation_impact(
    paper: Paper, rule: CitationImpactRule, reference_date: date, topic_citations: int
) -> tuple[int | None, bool]:
    if not (rule.enabled or rule.min_citations_after_years) or not paper.published_at:
        return None, False
    age_days = max(0, (reference_date - date.fromisoformat(paper.published_at)).days)
    count = paper.citation_count
    gated = False
    if rule.min_citations_after_years is not None and count is not None:
        years, minimum = rule.min_citations_after_years
        gated = age_days >= years * _YEAR_DAYS and count < minimum and topic_citations == 0
    boost = min(5, topic_citations) if rule.use_topic_citations else 0
    if count is None and not boost:
        return None, gated
    annual_rate = (count or 0) / max(1, age_days / _YEAR_DAYS)
    raw = sum(annual_rate + boost >= threshold for threshold in _CITATION_RATE_LEVELS)
    return (None if age_days <= rule.grace_days and raw < 4 else raw), gated


def evaluate_bibliometrics(
    config: BibliometricsConfig | None,
    paper: Paper,
    catalog: VenueCatalog,
    *,
    levels_max: int,
    reference_date: date,
    topic_citations: int = 0,
    has_non_journal_preprint_alias: bool = False,
) -> BibliometricResult:
    if config is None:
        return BibliometricResult()
    venue, venue_gated = _venue_impact(
        paper, config.venue_impact, catalog, has_non_journal_preprint_alias
    )
    citation, citation_gated = _citation_impact(
        paper, config.citation_impact, reference_date, topic_citations
    )
    weighted = tuple(
        (rule.weight, None if raw is None else (2 * raw * levels_max + 5) // 10)
        for rule, raw in ((config.venue_impact, venue), (config.citation_impact, citation))
        if rule.enabled
    )
    return BibliometricResult(weighted, venue_gated or citation_gated)
