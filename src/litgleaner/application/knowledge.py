"""知识库事实查询：不生成内容，不推断掌握程度，也不重算旧提取。"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from litgleaner.application.context import AppContext
from litgleaner.application.stages.extract import (
    extraction_input_hash,
    extraction_producer_version,
)
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.knowledge import (
    Concept,
    ConceptAlias,
    ConceptKind,
    ConceptOccurrence,
    concept_kind,
)
from litgleaner.domain.paper import Paper
from litgleaner.domain.reading import BBox
from litgleaner.ports.store import FullTextState


@dataclass(frozen=True)
class OccurrenceView:
    occurrence: ConceptOccurrence
    paper_title: str
    stale: bool
    definition_authorship: Literal["author"] | None


@dataclass(frozen=True)
class Definition:
    quote: str
    paper_id: str
    page: int
    bbox: BBox | None
    stale: bool
    authorship: Literal["author"] = "author"


@dataclass(frozen=True)
class ConceptSummary:
    concept: Concept
    aliases: tuple[ConceptAlias, ...]
    papers: int
    definition: Definition | None
    kind: ConceptKind | None


@dataclass(frozen=True)
class KnowledgePage:
    items: tuple[ConceptSummary, ...]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class ConceptDetail:
    concept: Concept
    aliases: tuple[ConceptAlias, ...]
    occurrences: tuple[OccurrenceView, ...]


@dataclass(frozen=True)
class PaperConcept:
    concept: Concept
    occurrence: OccurrenceView


def _stale(
    ctx: AppContext,
    item: ConceptOccurrence,
    fulltexts: Mapping[str, FullTextState],
    producer: str | None,
) -> bool:
    state = fulltexts.get(item.paper_id)
    if state is None or state.doc_key is None:
        return True
    expected = extraction_input_hash(
        state.doc_key,
        ctx.settings.chunker,
        ctx.settings.reading_language,
        ctx.settings.assess_token_budget,
    )
    return item.input_hash != expected or (
        producer is not None and item.producer_version != producer
    )


def _occurrence(
    ctx: AppContext,
    item: ConceptOccurrence,
    papers: Mapping[str, Paper],
    fulltexts: Mapping[str, FullTextState],
    producer: str | None,
) -> OccurrenceView:
    paper = papers.get(item.paper_id)
    item = replace(item, definition=item.definition if item.verified else None)
    return OccurrenceView(
        item,
        paper.title if paper else item.paper_id,
        _stale(ctx, item, fulltexts, producer),
        "author" if item.verified and item.definition else None,
    )


def _build_summary(
    ctx: AppContext,
    item: Concept,
    aliases: tuple[ConceptAlias, ...],
    occurrences: tuple[ConceptOccurrence, ...],
    *,
    fulltexts: Mapping[str, FullTextState],
    producer: str | None,
) -> ConceptSummary:
    candidates = [o for o in occurrences if o.verified and o.definition]
    candidates.sort(key=lambda o: (_stale(ctx, o, fulltexts, producer), o.created_at, o.paper_id))
    chosen = candidates[0] if candidates else None
    definition = (
        Definition(
            chosen.definition or "",
            chosen.paper_id,
            chosen.page,
            chosen.bbox,
            _stale(ctx, chosen, fulltexts, producer),
        )
        if chosen
        else None
    )
    return ConceptSummary(item, aliases, len(occurrences), definition, concept_kind(occurrences))


def summaries(ctx: AppContext, items: Sequence[Concept]) -> dict[str, ConceptSummary]:
    if not items:
        return {}
    ids = [item.id for item in items]
    occurrences = ctx.store.knowledge.occurrences_for(ids)
    aliases = ctx.store.knowledge.aliases_for(ids)
    paper_ids = {o.paper_id for group in occurrences.values() for o in group}
    fulltexts = ctx.store.papers.fulltexts_of(paper_ids)
    producer = extraction_producer_version(ctx)
    return {
        item.id: _build_summary(
            ctx,
            item,
            aliases.get(item.id, ()),
            occurrences.get(item.id, ()),
            fulltexts=fulltexts,
            producer=producer,
        )
        for item in items
    }


def summary(ctx: AppContext, item: Concept) -> ConceptSummary:
    return summaries(ctx, (item,))[item.id]


def concepts(
    ctx: AppContext,
    *,
    topic_id: str | None = None,
    query: str = "",
    limit: int = 50,
    offset: int = 0,
) -> KnowledgePage:
    if not 1 <= limit <= 200 or offset < 0 or len(query) > 500:
        raise InvalidRequest("知识库查询参数越界")
    items = ctx.store.knowledge.list(topic_id, query, limit, offset)
    by_id = summaries(ctx, items)
    return KnowledgePage(
        tuple(by_id[item.id] for item in items),
        ctx.store.knowledge.count(topic_id, query),
        limit,
        offset,
    )


def concept(ctx: AppContext, concept_id: str) -> ConceptDetail:
    item = ctx.store.knowledge.get(concept_id)
    if item is None:
        raise NotFound("概念不存在")
    occurrences = ctx.store.knowledge.occurrences(item.id)
    paper_ids = {o.paper_id for o in occurrences}
    papers = ctx.store.papers.get_many(paper_ids)
    fulltexts = ctx.store.papers.fulltexts_of(paper_ids)
    producer = extraction_producer_version(ctx)
    return ConceptDetail(
        item,
        ctx.store.knowledge.aliases(item.id),
        tuple(_occurrence(ctx, o, papers, fulltexts, producer) for o in occurrences),
    )


def paper_concepts(ctx: AppContext, paper_id: str) -> tuple[PaperConcept, ...]:
    paper = ctx.store.papers.get(paper_id)
    if paper is None:
        raise NotFound("论文不存在")
    occurrences = ctx.store.knowledge.for_paper(paper_id)
    found = ctx.store.knowledge.get_many(o.concept_id for o in occurrences)
    fulltexts = ctx.store.papers.fulltexts_of((paper_id,))
    papers = {paper_id: paper}
    producer = extraction_producer_version(ctx)
    return tuple(
        PaperConcept(item, _occurrence(ctx, o, papers, fulltexts, producer))
        for o in occurrences
        if (item := found.get(o.concept_id)) is not None
    )
