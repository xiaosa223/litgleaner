"""用已启用来源的精确标题记录核验锚点论文，不调用模型。"""

import logging
from datetime import date

from litgleaner.application.context import AppContext
from litgleaner.domain.identity import normalize_doi, title_key
from litgleaner.domain.query import HistoricalSearch, KeywordSearch
from litgleaner.domain.topic_draft import AnchorWork, TopicDraft

logger = logging.getLogger(__name__)


def _resolve(ctx: AppContext, work: AnchorWork, warnings: list[str]) -> AnchorWork:
    query = HistoricalSearch(
        terms=(),
        required=((work.title,),),
        since=date(1900, 1, 1),
        until=ctx.clock().astimezone(ctx.settings.timezone).date(),
        category="highly_cited",
        limit=10,
    )
    dois: set[str] = set()
    for name, source in ctx.sources.items():
        if HistoricalSearch in source.capabilities:
            lookup: HistoricalSearch | KeywordSearch = query
        elif KeywordSearch in source.capabilities:
            lookup = KeywordSearch(terms=(), required=((work.title,),))
        else:
            continue
        try:
            result = source.fetch(lookup, None)
        except Exception:
            warning = f"来源 {name} 未能核验锚点论文：{work.title}"
            warnings.append(warning)
            logger.warning(warning)
            continue
        for record in result.records:
            if title_key(record.title) == title_key(work.title) and (
                doi := normalize_doi(record.doi)
            ):
                dois.add(doi)
    return work.model_copy(update={"doi": next(iter(dois)) if len(dois) == 1 else None})


def resolve_anchor_works(ctx: AppContext, draft: TopicDraft) -> TopicDraft:
    warnings = list(draft.warnings)
    works = tuple(_resolve(ctx, work, warnings) for work in draft.anchor_works)
    return draft.model_copy(update={"anchor_works": works, "warnings": tuple(warnings)})
