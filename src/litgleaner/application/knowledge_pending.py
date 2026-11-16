from dataclasses import dataclass

from litgleaner.application import concept_links, corrections, knowledge, learning
from litgleaner.application.context import AppContext
from litgleaner.application.personal_knowledge import (
    AliasView,
    Personal,
    aliases,
    snapshot,
    status_of,
)
from litgleaner.domain.concept_status import PENDING_ROLES, ConceptStatus, ReadOccurrence
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.knowledge import ConceptKind, ConceptOccurrence, ConceptRole
from litgleaner.domain.mastery import MasteryState

PER_PAPER = 8
MAX_PAPERS = 50
_ROLE_ORDER: dict[ConceptRole, int] = {"core": 0, "prerequisite": 1, "mentioned": 2}


@dataclass(frozen=True)
class AuthorDefinition:
    quote: str
    page: int


@dataclass(frozen=True)
class PendingConcept:
    concept_id: str
    name: str
    aliases: tuple[AliasView, ...]
    role: ConceptRole
    definition: AuthorDefinition | None
    kind: ConceptKind | None


@dataclass(frozen=True)
class PendingPaper:
    paper_id: str
    title: str
    read_at: str
    total: int
    concepts: tuple[PendingConcept, ...]


@dataclass(frozen=True)
class PendingPage:
    items: tuple[PendingPaper, ...]
    papers: int
    concepts: int
    limit: int
    offset: int


@dataclass(frozen=True)
class ConceptState:
    concept_id: str
    status: ConceptStatus
    mastery: MasteryState


@dataclass(frozen=True)
class PaperConceptState:
    concept_id: str
    root_id: str
    name: str
    aliases: tuple[AliasView, ...]
    role: ConceptRole
    definition: AuthorDefinition | None
    status: ConceptStatus
    level: int
    kind: ConceptKind | None


def _pending_by_paper(personal: Personal) -> dict[str, list[tuple[ReadOccurrence, str]]]:
    grouped: dict[str, list[tuple[ReadOccurrence, str]]] = {}
    for root, occurrences in personal.read.items():
        if personal.statuses.get(root) != "pending":
            continue
        for item in occurrences:
            if item.role in PENDING_ROLES:
                grouped.setdefault(item.paper_id, []).append((item, root))
    return grouped


def _in_paper(ctx: AppContext, concept_id: str, paper_id: str) -> ConceptOccurrence | None:
    return next(
        (o for o in ctx.store.knowledge.occurrences(concept_id) if o.paper_id == paper_id), None
    )


def _pending_concept(ctx: AppContext, root: str, name: str, item: ReadOccurrence) -> PendingConcept:
    found = _in_paper(ctx, item.concept_id, item.paper_id)
    definition = (
        AuthorDefinition(found.definition, found.page)
        if found is not None and found.verified and found.definition
        else None
    )
    return PendingConcept(
        root, name, aliases(ctx, root), item.role, definition, found.kind if found else None
    )


def _paper(
    ctx: AppContext, paper_id: str, title: str, entries: list[tuple[ReadOccurrence, str]]
) -> PendingPaper:
    named: dict[str, tuple[int, str, ReadOccurrence]] = {}
    for item, root in entries:
        concept = ctx.store.knowledge.get(root)
        rank = _ROLE_ORDER[item.role]
        if concept is not None and (root not in named or rank < named[root][0]):
            named[root] = (rank, concept.name, item)
    ordered = sorted(named.items(), key=lambda kv: (kv[1][0], kv[1][1].casefold(), kv[0]))
    shown = tuple(
        _pending_concept(ctx, root, name, item) for root, (_, name, item) in ordered[:PER_PAPER]
    )
    return PendingPaper(paper_id, title, max(e[0].read_at for e in entries), len(named), shown)


def pending(ctx: AppContext, *, limit: int = 5, offset: int = 0) -> PendingPage:
    if not 1 <= limit <= MAX_PAPERS or offset < 0:
        raise InvalidRequest("待整理查询参数越界")
    personal = snapshot(ctx)
    grouped = _pending_by_paper(personal)
    order = sorted(grouped, key=lambda pid: (max(e[0].read_at for e in grouped[pid]), pid))
    order.reverse()
    chosen = order[offset : offset + limit]
    titles = corrections.titles(ctx, chosen)
    items = tuple(_paper(ctx, pid, titles[pid], grouped[pid]) for pid in chosen)
    roots = {root for entries in grouped.values() for _, root in entries}
    return PendingPage(items, len(grouped), len(roots), limit, offset)


def _state(ctx: AppContext, root: str, mastery: MasteryState) -> ConceptState:
    return ConceptState(root, status_of(snapshot(ctx), root, mastery), mastery)


def stance(ctx: AppContext, concept_id: str, value: str) -> ConceptState:
    if value not in learning.STANCES:
        raise InvalidRequest("表态只能是 track 或 dismiss")
    root = concept_links.canonical(ctx).get(concept_id, concept_id)
    chosen = learning.STANCES[learning.STANCES.index(value)]
    return _state(ctx, root, learning.record_stance(ctx, concept_id, chosen))


def dismiss_pending(ctx: AppContext, paper_id: str) -> int:
    if ctx.store.papers.get(paper_id) is None:
        raise NotFound("论文不存在")
    entries = _pending_by_paper(snapshot(ctx)).get(paper_id, [])
    roots = sorted({root for _, root in entries})
    for root in roots:
        learning.record_stance(ctx, root, "dismiss")
    return len(roots)


def paper_states(ctx: AppContext, paper_id: str) -> tuple[PaperConceptState, ...]:
    facts = knowledge.paper_concepts(ctx, paper_id)
    mapping = concept_links.canonical(ctx)
    personal = snapshot(ctx)
    roots = {mapping.get(f.concept.id, f.concept.id) for f in facts}
    states = learning.states(ctx, roots - set(personal.states))
    states.update({root: personal.states[root] for root in roots & set(personal.states)})
    result: list[PaperConceptState] = []
    for fact in facts:
        root = mapping.get(fact.concept.id, fact.concept.id)
        occurrence = fact.occurrence.occurrence
        definition = occurrence.definition if occurrence.verified else None
        result.append(
            PaperConceptState(
                fact.concept.id,
                root,
                fact.concept.name,
                aliases(ctx, fact.concept.id),
                occurrence.role,
                AuthorDefinition(definition, occurrence.page) if definition else None,
                status_of(personal, root, states[root]),
                states[root].level,
                occurrence.kind,
            )
        )
    result.sort(key=lambda item: (_ROLE_ORDER[item.role], item.name.casefold(), item.concept_id))
    return tuple(result)
