"""课题相关论文按发表载体汇总，供调研结果的主视图使用（ADR 0026）。"""

from litgleaner.application.context import AppContext
from litgleaner.application.reading_route import topic_snapshot
from litgleaner.application.survey_plan import require_topic
from litgleaner.application.survey_venues import (
    PaperVenue,
    PlacedVenue,
    VenueSummary,
    summarize_venues,
)
from litgleaner.domain.paper import Paper
from litgleaner.domain.venues import VenueCatalog, is_preprint


def _place(paper: Paper, catalog: VenueCatalog) -> PlacedVenue:
    entry = catalog.match(paper.issn, paper.venue)
    tier = entry.latest_value("tier") if entry else None
    impact = entry.latest_value("impact_factor") if entry else None
    preprint = is_preprint(
        paper.publication_types, paper.issn, matched=entry is not None, has_preprint_alias=False
    )
    name = (entry.name if entry else None) or paper.venue
    return PlacedVenue(
        name, PaperVenue(tier if isinstance(tier, str) else None, impact is not None, preprint)
    )


def topic_venues(ctx: AppContext, topic_id: str) -> VenueSummary:
    snapshot = topic_snapshot(ctx, require_topic(ctx, topic_id))
    return summarize_venues(
        {paper.id: _place(paper, ctx.venue_catalog) for paper in snapshot.papers}
    )
