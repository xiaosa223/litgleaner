from dataclasses import dataclass

from litgleaner.application import concept_links, concept_notes, corrections, knowledge, learning
from litgleaner.application.context import AppContext
from litgleaner.application.personal_knowledge import AliasView, aliases, snapshot, status_of
from litgleaner.domain.concept_note import ConceptNoteView
from litgleaner.domain.concept_status import PERSONAL_STATUSES, ConceptStatus
from litgleaner.domain.errors import NotFound
from litgleaner.domain.knowledge import ConceptRole
from litgleaner.domain.mastery import MasteryState, Rating


@dataclass(frozen=True)
class Appearance:
    paper_id: str
    title: str
    page: int
    role: ConceptRole
    read: bool
    definition: str | None
    stale: bool


@dataclass(frozen=True)
class ReviewRecord:
    created_at: str
    rating: Rating


@dataclass(frozen=True)
class PersonalDetail:
    concept_id: str
    name: str
    aliases: tuple[AliasView, ...]
    status: ConceptStatus
    mastery: MasteryState
    appearances: tuple[Appearance, ...]
    answers: tuple[learning.UserAnswer, ...]
    related: tuple[concept_links.RelatedView, ...]
    merged: tuple[concept_links.MergedName, ...]
    merges: tuple[concept_links.MergeView, ...]
    reviews: tuple[ReviewRecord, ...]
    user_note: ConceptNoteView | None = None


def _appearances(
    ctx: AppContext, members: tuple[str, ...], read: set[str]
) -> tuple[Appearance, ...]:
    views = [view for m in members for view in knowledge.concept(ctx, m).occurrences]
    titles = corrections.titles(ctx, (v.occurrence.paper_id for v in views))
    items = [
        Appearance(
            v.occurrence.paper_id,
            titles[v.occurrence.paper_id],
            v.occurrence.page,
            v.occurrence.role,
            v.occurrence.paper_id in read,
            v.occurrence.definition if v.definition_authorship == "author" else None,
            v.stale,
        )
        for v in views
    ]
    items.sort(key=lambda a: (not a.read, a.definition is None, a.title.casefold(), a.paper_id))
    return tuple(items)


def _reviews(ctx: AppContext, members: tuple[str, ...]) -> tuple[ReviewRecord, ...]:
    events = ctx.store.learning.events(members)
    records = [
        ReviewRecord(e.created_at, e.rating)
        for m in members
        for e in events.get(m, ())
        if e.kind == "review" and e.rating is not None
    ]
    return tuple(sorted(records, key=lambda r: r.created_at, reverse=True))


def personal_merges(ctx: AppContext) -> tuple[concept_links.MergeView, ...]:
    personal = snapshot(ctx)
    mapping = concept_links.canonical(ctx)
    mine = {root for root, value in personal.statuses.items() if value in PERSONAL_STATUSES}
    return tuple(
        view
        for view in concept_links.pending_merges(ctx)
        if mapping.get(view.from_id, view.from_id) in mine
        or mapping.get(view.into_id, view.into_id) in mine
    )


def detail(ctx: AppContext, concept_id: str) -> PersonalDetail:
    root = concept_links.canonical(ctx).get(concept_id, concept_id)
    concept = ctx.store.knowledge.get(root)
    if concept is None:
        raise NotFound("概念不存在")
    members = concept_links.groups(ctx, (root,))[root]
    personal = snapshot(ctx)
    mastery = personal.states.get(root) or learning.states(ctx, (root,))[root]
    read = {o.paper_id for o in personal.read.get(root, ())}
    merges = tuple(
        view
        for view in concept_links.pending_merges(ctx)
        if view.from_id in members or view.into_id in members
    )
    note = concept_notes.latest(ctx, (root,)).get(root)
    return PersonalDetail(
        root,
        concept.name,
        aliases(ctx, root),
        status_of(personal, root, mastery),
        mastery,
        _appearances(ctx, members, read),
        learning.answers_by_concept(ctx).get(root, ()),
        concept_links.related(ctx, root),
        concept_links.merged_into(ctx, root),
        merges,
        _reviews(ctx, members),
        note if note and note.body.strip() else None,
    )
