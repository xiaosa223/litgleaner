from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta

from litgleaner.application import concept_links, corrections, learning, review_recall
from litgleaner.application.context import AppContext
from litgleaner.application.personal_knowledge import (
    AliasView,
    Personal,
    aliases,
    snapshot,
)
from litgleaner.domain.concept_status import PERSONAL_STATUSES, ConceptStatus
from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.guidance import AnswerCard
from litgleaner.domain.mastery import DEFAULT_POLICY
from litgleaner.domain.review_prompt import (
    PastAnswer,
    ReviewMaterials,
    ReviewPrompt,
    SourcePage,
    choose_prompt,
)
from litgleaner.domain.review_queue import QueueEntry, due_queue, introduced_since, next_due_at


@dataclass(frozen=True)
class ReviewSummary:
    due: int
    next_due_at: str | None
    tomorrow: int
    learning: int
    mastered: int
    pending: int
    session_limit: int


@dataclass(frozen=True)
class ReviewItem:
    concept_id: str
    name: str
    aliases: tuple[AliasView, ...]
    status: ConceptStatus
    level: int
    reviews: int
    due_at: str | None
    prompt: ReviewPrompt
    paper_titles: Mapping[str, str]
    review_key: str
    recall: review_recall.RecallView | None


@dataclass(frozen=True)
class ReviewSession:
    items: tuple[ReviewItem, ...]
    due: int
    limit: int


def _entries(personal: Personal) -> tuple[QueueEntry, ...]:
    return tuple(
        QueueEntry(root, personal.states[root])
        for root in sorted(personal.statuses)
        if personal.statuses[root] in PERSONAL_STATUSES
    )


def _day_start(ctx: AppContext) -> str:
    local = ctx.clock().astimezone(ctx.settings.timezone)
    return datetime.combine(local.date(), time(), ctx.settings.timezone).isoformat()


def _queue(ctx: AppContext, entries: tuple[QueueEntry, ...]) -> tuple[str, ...]:
    introduced = introduced_since(entries, _day_start(ctx))
    return due_queue(entries, now=ctx.now_iso(), introduced_today=introduced)


def _pending(ctx: AppContext, personal: Personal) -> dict[str, AnswerCard]:
    mapping = concept_links.canonical(ctx)
    pending: dict[str, AnswerCard] = {}
    for card in ctx.store.learning.latest_recalls():
        assert card.concept_id is not None
        root = mapping.get(card.concept_id, card.concept_id)
        if personal.statuses.get(root) in PERSONAL_STATUSES and not review_recall.completed(
            ctx, card
        ):
            pending.setdefault(root, card)
    return pending


def summary(ctx: AppContext) -> ReviewSummary:
    personal = snapshot(ctx)
    entries = _entries(personal)
    tomorrow = (ctx.clock() + timedelta(days=1)).isoformat()
    statuses = list(personal.statuses.values())
    pending = _pending(ctx, personal)
    return ReviewSummary(
        len(set(_queue(ctx, entries)) | pending.keys()),
        ctx.now_iso() if pending else next_due_at(entries),
        len(due_queue(entries, now=tomorrow, introduced_today=0)),
        statuses.count("learning"),
        statuses.count("mastered"),
        statuses.count("pending"),
        DEFAULT_POLICY.session_limit,
    )


def _guide_text(ctx: AppContext, members: tuple[str, ...], papers: list[str]) -> str | None:
    for paper_id in papers:
        guide = ctx.store.learning.latest_guide(paper_id)
        for item in guide.concepts if guide else ():
            if item.concept_id in members:
                return item.explanation.text
    return None


def _materials(
    ctx: AppContext,
    members: tuple[str, ...],
    personal: Personal,
    answers: tuple[learning.UserAnswer, ...],
) -> ReviewMaterials:
    read = {o.paper_id for o in personal.read.get(members[0], ())}
    occurrences = [o for m in members for o in ctx.store.knowledge.occurrences(m)]
    occurrences.sort(key=lambda o: (o.paper_id not in read, o.created_at, o.paper_id))
    names = [a.name for m in members for a in ctx.store.knowledge.aliases(m)]
    first = occurrences[0] if occurrences else None
    return ReviewMaterials(
        names=tuple(dict.fromkeys(names)),
        answers=tuple(
            PastAnswer(a.card_id, a.paper_id, a.question, a.text, a.verdict, a.overall)
            for a in answers
            if a.can_explain
        ),
        definitions=tuple(
            SourcePage(o.paper_id, o.page, o.definition)
            for o in occurrences
            if o.verified and o.definition
        ),
        guide_text=_guide_text(ctx, members, [o.paper_id for o in occurrences]),
        source=SourcePage(first.paper_id, first.page, None) if first else None,
    )


def _papers(prompt: ReviewPrompt) -> set[str]:
    found = {a.paper_id for a in prompt.answers}
    for page in (prompt.definition, prompt.source):
        if page is not None:
            found.add(page.paper_id)
    return found


def session(ctx: AppContext) -> ReviewSession:
    personal = snapshot(ctx)
    queue = _queue(ctx, _entries(personal))
    pending = _pending(ctx, personal)
    queue = tuple(dict.fromkeys((*pending, *queue)))
    chosen = queue[: DEFAULT_POLICY.session_limit]
    groups = concept_links.groups(ctx, chosen)
    answers = learning.answers_by_concept(ctx)
    items: list[ReviewItem] = []
    for root in chosen:
        concept = ctx.store.knowledge.get(root)
        if concept is None:
            continue
        state = personal.states[root]
        recall = pending.get(root)
        past = tuple(a for a in answers.get(root, ()) if recall is None or a.card_id != recall.id)
        materials = _materials(ctx, groups[root], personal, past)
        prompt = choose_prompt(materials, state.reviews)
        items.append(
            ReviewItem(
                root,
                concept.name,
                aliases(ctx, root),
                personal.statuses[root],
                state.level,
                state.reviews,
                state.due_at,
                prompt,
                corrections.titles(ctx, _papers(prompt)),
                recall.review_key
                if recall and recall.review_key
                else review_recall.key_for(root, state),
                review_recall.view(ctx, recall) if recall else None,
            )
        )
    return ReviewSession(tuple(items), len(queue), DEFAULT_POLICY.session_limit)


def save_recall(
    ctx: AppContext, concept_id: str, review_key: str, text: str
) -> review_recall.RecallView:
    with ctx.store.atomic():
        item = next((i for i in session(ctx).items if i.concept_id == concept_id), None)
        if item is None or item.review_key != review_key:
            raise InvalidRequest("本次复习已变化，请重新打开复习会话")
        return review_recall.save(
            ctx, concept_id, review_key, name=item.name, prompt=item.prompt, text=text
        )
