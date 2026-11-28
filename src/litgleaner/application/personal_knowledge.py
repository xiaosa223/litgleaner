from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Literal

from litgleaner.application import concept_links, concept_notes, corrections, knowledge, learning
from litgleaner.application.context import AppContext
from litgleaner.domain.concept_hygiene import is_noise_concept_name
from litgleaner.domain.concept_note import ConceptNoteView
from litgleaner.domain.concept_status import (
    PERSONAL_STATUSES,
    ConceptStatus,
    ReadOccurrence,
    concept_status,
    read_concept_status,
    week_start,
)
from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.knowledge import (
    CONCEPT_KINDS,
    Concept,
    ConceptKind,
    concept_kind,
    normalize_concept_name,
)
from litgleaner.domain.mastery import MasteryState

StatusFilter = Literal["all", "learning", "mastered", "dismissed"]
Grouping = Literal["recent", "paper", "kind"]
STATUS_FILTERS: tuple[StatusFilter, ...] = ("all", "learning", "mastered", "dismissed")
GROUPINGS: tuple[Grouping, ...] = ("recent", "paper", "kind")
MAX_LIMIT = 200


@dataclass(frozen=True)
class Personal:
    states: Mapping[str, MasteryState]
    statuses: Mapping[str, ConceptStatus]
    read: Mapping[str, tuple[ReadOccurrence, ...]]

    def touched_at(self, root: str) -> str | None:
        times = [o.read_at for o in self.read.get(root, ())]
        last = self.states[root].last_activity_at
        if last is not None:
            times.append(last)
        return max(times) if times else None


@dataclass(frozen=True)
class AliasView:
    name: str
    language: str | None


@dataclass(frozen=True)
class OneLine:
    text: str
    authorship: Literal["user", "author"]
    paper_id: str
    page: int | None


@dataclass(frozen=True)
class MyConcept:
    concept_id: str
    name: str
    aliases: tuple[AliasView, ...]
    status: ConceptStatus
    level: int
    due_at: str | None
    papers: int
    kind: ConceptKind | None
    line: OneLine | None
    touched_at: str | None


@dataclass(frozen=True)
class MyConceptRow:
    group: str
    group_title: str
    concept: MyConcept


@dataclass(frozen=True)
class StatusCounts:
    learning: int
    mastered: int
    pending: int
    dismissed: int


@dataclass(frozen=True)
class MyConceptsPage:
    items: tuple[MyConceptRow, ...]
    total: int
    concepts: int
    counts: StatusCounts
    limit: int
    offset: int


Row = tuple[str, str, Concept]


def snapshot(ctx: AppContext) -> Personal:
    mapping = concept_links.canonical(ctx)
    read: dict[str, list[ReadOccurrence]] = {}
    for item in ctx.store.learning.read_occurrences():
        read.setdefault(mapping.get(item.concept_id, item.concept_id), []).append(item)
    touched = set(ctx.store.learning.concepts_with_events()) | set(learning.answered_at(ctx))
    roots = {mapping.get(cid, cid) for cid in touched} | set(read)
    states = learning.states(ctx, roots)
    concepts = ctx.store.knowledge.get_many(read)
    statuses = {
        root: read_concept_status(
            states[root],
            read.get(root, ()),
            pending_eligible=root in concepts and not is_noise_concept_name(concepts[root].name),
        )
        for root in roots
    }
    return Personal(states, statuses, {key: tuple(value) for key, value in read.items()})


def status_of(personal: Personal, root: str, state: MasteryState) -> ConceptStatus:
    return personal.statuses.get(root) or concept_status(state, ())


def counts(personal: Personal) -> StatusCounts:
    values = list(personal.statuses.values())
    return StatusCounts(
        values.count("learning"),
        values.count("mastered"),
        values.count("pending"),
        values.count("dismissed"),
    )


def aliases(ctx: AppContext, concept_id: str) -> tuple[AliasView, ...]:
    return tuple(AliasView(a.name, a.language) for a in ctx.store.knowledge.aliases(concept_id))


def _chosen(
    ctx: AppContext, personal: Personal, status: StatusFilter, query: str
) -> dict[str, Concept]:
    roots = sorted(
        root
        for root, value in personal.statuses.items()
        if (value in PERSONAL_STATUSES if status == "all" else value == status)
    )
    loaded = ctx.store.knowledge.get_many(roots)
    wanted = normalize_concept_name(query) if query.strip() else ""
    members = concept_links.groups(ctx, roots) if wanted else {}
    alias_map = (
        ctx.store.knowledge.aliases_for({m for group in members.values() for m in group})
        if wanted
        else {}
    )
    note_matches = (
        {
            root
            for root, note in concept_notes.latest(ctx, roots).items()
            if wanted in normalize_concept_name(note.body)
        }
        if wanted
        else set()
    )
    chosen: dict[str, Concept] = {}
    for root in roots:
        concept = loaded.get(root)
        if concept is None:
            continue
        if (
            wanted
            and root not in note_matches
            and not any(
                wanted in alias.normalized_name
                for member in members[root]
                for alias in alias_map.get(member, ())
            )
        ):
            continue
        chosen[root] = concept
    return chosen


def _recent_rows(ctx: AppContext, personal: Personal, chosen: Mapping[str, Concept]) -> list[Row]:
    zone = ctx.settings.timezone
    ordered = sorted(chosen.items(), key=lambda item: (item[1].name.casefold(), item[0]))
    ordered.sort(key=lambda item: personal.touched_at(item[0]) or "", reverse=True)
    rows: list[Row] = []
    for root, concept in ordered:
        touched = personal.touched_at(root)
        rows.append((week_start(touched, zone) if touched else "", "", concept))
    return rows


def _paper_rows(ctx: AppContext, personal: Personal, chosen: Mapping[str, Concept]) -> list[Row]:
    read_at: dict[str, str] = {}
    pairs: list[tuple[str, Concept]] = []
    for root, concept in chosen.items():
        papers = {o.paper_id for o in personal.read.get(root, ())}
        for item in personal.read.get(root, ()):
            read_at[item.paper_id] = max(read_at.get(item.paper_id, ""), item.read_at)
        pairs.extend((paper_id, concept) for paper_id in (sorted(papers) or [""]))
    titles = corrections.titles(ctx, read_at)
    pairs.sort(key=lambda pair: (pair[1].name.casefold(), pair[1].id))
    pairs.sort(key=lambda pair: (read_at.get(pair[0], ""), pair[0]), reverse=True)
    return [(paper_id, titles.get(paper_id, ""), concept) for paper_id, concept in pairs]


def _kind_rows(ctx: AppContext, personal: Personal, chosen: Mapping[str, Concept]) -> list[Row]:
    order: dict[str, int] = {kind: index for index, kind in enumerate(CONCEPT_KINDS)}
    occurrences = ctx.store.knowledge.occurrences_for(chosen)
    rows: list[Row] = [
        (concept_kind(occurrences.get(root, ())) or "", "", concept)
        for root, concept in chosen.items()
    ]
    rows.sort(key=lambda row: (row[2].name.casefold(), row[2].id))
    rows.sort(key=lambda row: order.get(row[0], len(order)))
    return rows


_ROWS: dict[str, Callable[[AppContext, Personal, Mapping[str, Concept]], list[Row]]] = {
    "recent": _recent_rows,
    "paper": _paper_rows,
    "kind": _kind_rows,
}


def _line(
    summary: knowledge.ConceptSummary,
    answers: tuple[learning.UserAnswer, ...],
    note: ConceptNoteView | None,
) -> OneLine | None:
    if note is not None and note.body.strip():
        return OneLine(note.body, "user", "", None)
    mine = next((a for a in answers if a.trustworthy), None)
    if mine is not None:
        return OneLine(mine.text, "user", mine.paper_id, None)
    found = summary.definition
    return OneLine(found.quote, "author", found.paper_id, found.page) if found else None


def my_concept(
    ctx: AppContext,
    personal: Personal,
    concept: Concept,
    answers: Mapping[str, tuple[learning.UserAnswer, ...]],
    *,
    preloaded: knowledge.ConceptSummary | None = None,
    note: ConceptNoteView | None = None,
) -> MyConcept:
    summary = preloaded or knowledge.summary(ctx, concept)
    state = personal.states[concept.id]
    return MyConcept(
        concept.id,
        concept.name,
        tuple(AliasView(a.name, a.language) for a in summary.aliases),
        status_of(personal, concept.id, state),
        state.level,
        state.due_at,
        summary.papers,
        summary.kind,
        _line(summary, answers.get(concept.id, ()), note),
        personal.touched_at(concept.id),
    )


def my_concepts(
    ctx: AppContext,
    *,
    status: str = "all",
    group: str = "recent",
    query: str = "",
    limit: int = 50,
    offset: int = 0,
) -> MyConceptsPage:
    if status not in STATUS_FILTERS or group not in GROUPINGS:
        raise InvalidRequest("状态或分组不受支持")
    if not 1 <= limit <= MAX_LIMIT or offset < 0 or len(query) > 500:
        raise InvalidRequest("知识库查询参数越界")
    personal = snapshot(ctx)
    chosen = _chosen(ctx, personal, STATUS_FILTERS[STATUS_FILTERS.index(status)], query)
    rows = _ROWS[group](ctx, personal, chosen)
    page = rows[offset : offset + limit]
    summaries = knowledge.summaries(ctx, [concept for _, _, concept in page])
    answers = learning.answers_by_concept(ctx)
    notes = concept_notes.latest(ctx, (concept.id for _, _, concept in page))
    items = tuple(
        MyConceptRow(
            key,
            title,
            my_concept(
                ctx,
                personal,
                concept,
                answers,
                preloaded=summaries[concept.id],
                note=notes.get(concept.id),
            ),
        )
        for key, title, concept in page
    )
    return MyConceptsPage(items, len(rows), len(chosen), counts(personal), limit, offset)
