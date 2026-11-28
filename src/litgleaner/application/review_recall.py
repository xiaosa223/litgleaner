from dataclasses import dataclass

from ulid import ULID

from litgleaner.application import answers, concept_links, learning
from litgleaner.application.context import AppContext
from litgleaner.application.guide import JobState
from litgleaner.application.paper_mentions import save_card
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.guidance import AnswerCard, Evaluation, RecallQuestion
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.mastery import MasteryEvent, MasteryState, QuestionKind
from litgleaner.domain.review_prompt import ReviewPrompt


@dataclass(frozen=True)
class RecallView:
    card: AnswerCard
    evaluation: Evaluation | None
    evaluation_state: JobState
    evaluate_configured: bool
    evaluate_estimated_usd: float | None


def key_for(concept_id: str, state: MasteryState) -> str:
    return stable_hash((concept_id, state.due_at, state.reviews))


def require(ctx: AppContext, card_id: str) -> AnswerCard:
    card = ctx.store.learning.card(card_id)
    if card is None or card.concept_id is None:
        raise NotFound("复习回忆不存在")
    return card


def view(ctx: AppContext, card: AnswerCard) -> RecallView:
    return RecallView(
        card,
        ctx.store.learning.evaluation(card.id),
        answers.evaluation_state(ctx, card),
        answers.TASK in ctx.llm.routes,
        ctx.store.runs.average_llm_cost(answers.TASK),
    )


def completed(ctx: AppContext, card: AnswerCard) -> bool:
    assert card.concept_id is not None and card.review_key is not None
    revisions = ctx.store.learning.recall_cards(card.concept_id, card.review_key)
    first = revisions[0] if revisions else card
    ids = {c.id for c in revisions}
    members = concept_links.groups(ctx, (card.concept_id,))[card.concept_id]
    events = ctx.store.learning.events(members)
    return any(
        event.kind in {"review", "override", "dismiss"}
        and (event.source_id in ids or (event.created_at, event.id) > (first.created_at, first.id))
        for group in events.values()
        for event in group
    )


def recall_question(
    ctx: AppContext, concept_id: str, name: str, prompt: ReviewPrompt
) -> RecallQuestion:
    form = prompt.form
    kind: QuestionKind = "understand"
    if prompt.form == "reanswer" and prompt.answers:
        previous = ctx.store.learning.card(prompt.answers[0].card_id)
        if previous is not None:
            kind = answers.question_for(ctx, previous).kind
        if previous and previous.review_question and previous.review_question.form == "recognize":
            form = "recognize"
    text_prompt = (
        f"下面这段定义说的是哪个概念？\n{prompt.prompt}"
        if prompt.form == "recognize"
        else prompt.prompt
        if prompt.form == "reanswer" and prompt.prompt
        else f"请用自己的话解释 {name} 的含义和在论文中的作用。"
    )
    return RecallQuestion(
        index=0,
        kind=kind,
        text=text_prompt,
        concept_ids=(concept_id,),
        form=form,
    )


def save(
    ctx: AppContext, concept_id: str, review_key: str, *, name: str, prompt: ReviewPrompt, text: str
) -> RecallView:
    text = text.strip()
    if not text or len(text) > 2000:
        raise InvalidRequest("回忆不能为空，且不超过 2000 字")
    saved = ctx.store.learning.recall_cards(concept_id, review_key)
    if saved and saved[-1].text == text:
        return view(ctx, saved[-1])
    source = prompt.source or prompt.definition
    if source is None:
        raise InvalidRequest("这个概念还没有可用于核对的论文")
    paper_id = (
        prompt.answers[0].paper_id
        if prompt.form == "reanswer" and prompt.answers
        else source.paper_id
    )
    card = save_card(
        ctx,
        AnswerCard(
            id=str(ULID()),
            paper_id=paper_id,
            explanation_id=None,
            question_index=0,
            revision=1,
            text=text,
            created_at=ctx.now_iso(),
            concept_id=concept_id,
            review_key=review_key,
            review_question=recall_question(ctx, concept_id, name, prompt),
        ),
    )
    return view(ctx, card)


def evaluate(ctx: AppContext, card_id: str) -> RecallView:
    card = require(ctx, card_id)
    if ctx.store.learning.evaluation(card.id) is None:
        answers.queue_evaluation(ctx, card)
    return view(ctx, card)


def rate(ctx: AppContext, concept_id: str, card_id: str, rating: str) -> MasteryState:
    if rating not in learning.RATINGS:
        raise InvalidRequest("自评只能是 remembered、fuzzy 或 forgot")
    with ctx.store.atomic():
        card = require(ctx, card_id)
        mapping = concept_links.canonical(ctx)
        root = mapping.get(concept_id, concept_id)
        assert card.concept_id is not None
        if mapping.get(card.concept_id, card.concept_id) != root:
            raise NotFound("这份回忆不属于当前概念")
        if completed(ctx, card):
            return learning.states(ctx, (root,))[root]
        event = MasteryEvent(
            str(ULID()),
            root,
            "review",
            None,
            learning.RATINGS[learning.RATINGS.index(rating)],
            card.id,
            ctx.now_iso(),
        )
        ctx.store.learning.add_event(event)
        return learning.states(ctx, (root,))[root]
