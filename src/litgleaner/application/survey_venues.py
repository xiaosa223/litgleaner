"""调研候选按发表载体汇总（ADR 0026）：分区与影响因子只读用户导入的期刊目录。"""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass

from litgleaner.domain.identity import Alias, title_key
from litgleaner.domain.venues import VenueCatalog, is_preprint
from litgleaner.ports.survey_progress import PaperFact

VENUE_LIMIT = 12


@dataclass(frozen=True)
class PaperVenue:
    tier: str | None
    has_impact_factor: bool
    preprint: bool


@dataclass(frozen=True)
class VenueCount:
    name: str | None
    count: int
    tier: str | None
    preprint: bool


@dataclass(frozen=True)
class VenueSummary:
    total: int = 0
    with_metrics: int = 0
    preprints: int = 0
    items: tuple[VenueCount, ...] = ()


@dataclass(frozen=True)
class PlacedVenue:
    name: str | None
    venue: PaperVenue


def _place(
    fact: PaperFact, catalog: VenueCatalog, preprint_alias: Callable[[Alias], bool]
) -> PlacedVenue:
    entry = catalog.match(fact.issn, fact.venue)
    tier = entry.latest_value("tier") if entry else None
    impact = entry.latest_value("impact_factor") if entry else None
    preprint = is_preprint(
        fact.publication_types,
        fact.issn,
        matched=entry is not None,
        has_preprint_alias=any(preprint_alias(alias) for alias in fact.aliases),
    )
    name = (entry.name if entry else None) or fact.venue
    venue = PaperVenue(tier if isinstance(tier, str) else None, impact is not None, preprint)
    return PlacedVenue(name, venue)


def paper_venues(
    facts: Iterable[PaperFact], catalog: VenueCatalog, preprint_alias: Callable[[Alias], bool]
) -> dict[str, PlacedVenue]:
    return {fact.paper_id: _place(fact, catalog, preprint_alias) for fact in facts}


def summarize_venues(placed: Mapping[str, PlacedVenue]) -> VenueSummary:
    groups: dict[str, list[PlacedVenue]] = {}
    for item in placed.values():
        groups.setdefault(title_key(item.name or ""), []).append(item)
    counts = [
        VenueCount(
            members[0].name,
            len(members),
            next((m.venue.tier for m in members if m.venue.tier), None),
            any(m.venue.preprint for m in members),
        )
        for members in groups.values()
    ]
    counts.sort(key=lambda c: (-c.count, c.name is None, (c.name or "").casefold()))
    venues = [item.venue for item in placed.values()]
    return VenueSummary(
        total=len(venues),
        with_metrics=sum(bool(v.tier or v.has_impact_factor) for v in venues),
        preprints=sum(v.preprint for v in venues),
        items=tuple(counts[:VENUE_LIMIT]),
    )
