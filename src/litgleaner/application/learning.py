"""掌握程度、用户改等级、表态（要学、不用记）与复习自评。全部不调用模型（第 12.7 节）。"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ulid import ULID

from litgleaner.application import concept_links, corrections
from litgleaner.application.context import AppContext
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.guidance import AnswerCard, Evaluation, Guide
from litgleaner.domain.mastery import (
    DEFAULT_POLICY,
    MasteryEvent,
    MasteryState,
    Rating,
    Stance,
    compute_mastery,
    is_due,
)

RATINGS: tuple[Rating, ...] = ("remembered", "fuzzy", "forgot")
STANCES: tuple[Stance, ...] = ("track", "dismiss")
REVIEW_SCAN = 2000


@dataclass(frozen=True)
class UserAnswer:
    """用户自己写的话：只来自回答卡片的最新修订。"""

    card_id: str
    paper_id: str
    paper_title: str
    question: str
    text: str
    created_at: str
    verdict: str | None = None  # 评价对这个概念的判断；None 表示还没评价
    overall: str | None = None  # 整题评价：概念讲对但整题有误时，原话里可能夹着别的错误
    is_recall: bool = False
    can_explain: bool = True

    @property
    def trustworthy(self) -> bool:
        """可以作为锚点引用给读者：这个概念讲对了，整题也没有错误（或还没评价）。"""
        return (
            self.can_explain
            and self.verdict in {"correct", None}
            and self.overall in {"correct", None}
        )


_VERDICT_ORDER = {"correct": 0, None: 1, "missing": 2, "misunderstood": 3}
_OVERALL_ORDER = {"correct": 0, None: 1, "partial": 2, "incorrect": 3}


def states(
    ctx: AppContext, concept_ids: Iterable[str], *, before_paper: str | None = None
) -> dict[str, MasteryState]:
    """before_paper：给这篇论文写导读时，只把其他论文算作“见过”，正在读的这篇不算。"""
    ids = tuple(dict.fromkeys(concept_ids))
    members = concept_links.groups(ctx, ids)  # 确认合并后的概念一起算
    every = {m for group in members.values() for m in group}
    events = ctx.store.learning.events(every)
    seen = ctx.store.learning.seen(every, before_paper)
    return mastery_states(members, events, seen, answered_at(ctx))


def mastery_states(
    members: Mapping[str, tuple[str, ...]],
    events: Mapping[str, tuple[MasteryEvent, ...]],
    seen: frozenset[str],
    answered: Mapping[str, str],
) -> dict[str, MasteryState]:
    return {
        cid: compute_mastery(
            [e for m in members[cid] for e in events.get(m, ())],
            seen=any(m in seen for m in members[cid]),
            answered_at=min((answered[m] for m in members[cid] if m in answered), default=None),
            policy=DEFAULT_POLICY,
        )
        for cid in members
    }


def answered_at(ctx: AppContext) -> dict[str, str]:
    first = ctx.store.learning.first_answers()
    guides = ctx.store.learning.guides({explanation_id for explanation_id, _, _ in first})
    return first_answer_times(first, guides, ctx.store.learning.first_recalls())


def first_answer_times(
    first: Iterable[tuple[str, int, str]], guides: Mapping[str, Guide], recalls: Mapping[str, str]
) -> dict[str, str]:
    result: dict[str, str] = {}
    for explanation_id, index, created_at in first:
        guide = guides.get(explanation_id)
        if guide is None or index >= len(guide.questions):
            continue
        for concept_id in guide.questions[index].concept_ids:
            current = result.get(concept_id)
            if current is None or created_at < current:
                result[concept_id] = created_at
    for concept_id, created_at in recalls.items():
        result[concept_id] = min(result.get(concept_id, created_at), created_at)
    return result


def answers_by_concept(ctx: AppContext) -> dict[str, tuple[UserAnswer, ...]]:
    """每个概念下用户写过的回答（各问题的最新修订）。评价为“对”的在前，理解偏了的在后并标明，
    复习时不把错误理解当作参照。
    """
    mapping = concept_links.canonical(ctx)
    cards = ctx.store.learning.latest_cards(REVIEW_SCAN)
    guides = ctx.store.learning.guides(c.explanation_id for c in cards if c.explanation_id)
    evaluations = ctx.store.learning.evaluations(card.id for card in cards)
    titles = corrections.titles(ctx, (card.paper_id for card in cards))
    return group_answers(cards, guides, evaluations, titles, mapping)


def group_answers(
    cards: Iterable[AnswerCard],
    guides: Mapping[str, Guide],
    evaluations: Mapping[str, Evaluation],
    titles: Mapping[str, str],
    mapping: Mapping[str, str],
) -> dict[str, tuple[UserAnswer, ...]]:
    grouped: dict[str, list[UserAnswer]] = {}
    for card in cards:
        guide = guides.get(card.explanation_id) if card.explanation_id else None
        question = card.review_question or (guide.questions[card.question_index] if guide else None)
        if question is None:
            continue
        evaluation = evaluations.get(card.id)
        verdicts = {v.concept_id: v.verdict for v in evaluation.verdicts} if evaluation else {}
        for concept_id in question.concept_ids:
            item = _answer(
                card,
                titles[card.paper_id],
                question.text,
                verdicts.get(concept_id),
                evaluation.overall if evaluation else None,
            )
            grouped.setdefault(mapping.get(concept_id, concept_id), []).append(item)
    return {
        key: tuple(
            sorted(
                value,
                key=lambda a: (
                    _VERDICT_ORDER.get(a.verdict, 1),
                    _OVERALL_ORDER.get(a.overall, 1),
                ),
            )
        )
        for key, value in grouped.items()
    }


def _answer(
    card: AnswerCard, title: str, question: str, verdict: str | None, overall: str | None
) -> UserAnswer:
    return UserAnswer(
        card.id,
        card.paper_id,
        title,
        question,
        card.text,
        card.created_at,
        verdict,
        overall,
        card.concept_id is not None,
        card.review_question is None or card.review_question.form != "recognize",
    )


def _require(ctx: AppContext, concept_id: str) -> None:
    if ctx.store.knowledge.get(concept_id) is None:
        raise NotFound("概念不存在")


def _record(ctx: AppContext, event: MasteryEvent) -> MasteryState:
    ctx.store.learning.add_event(event)
    return states(ctx, (event.concept_id,))[event.concept_id]


def set_level(ctx: AppContext, concept_id: str, level: int) -> MasteryState:
    """用户直接改等级：优先于之前的系统评价，本身也记为一条事件。"""
    _require(ctx, concept_id)
    if type(level) is not int or not 0 <= level <= 3:
        raise InvalidRequest("掌握程度只能是 0–3")
    event = MasteryEvent(str(ULID()), concept_id, "override", level, None, None, ctx.now_iso())
    return _record(ctx, event)


def review(ctx: AppContext, concept_id: str, rating: str) -> MasteryState:
    """复习自评，不调用模型。只有在复习计划里且已到期的概念才能自评。"""
    _require(ctx, concept_id)
    if rating not in RATINGS:
        raise InvalidRequest("自评只能是 remembered、fuzzy 或 forgot")
    if not is_due(states(ctx, (concept_id,))[concept_id], ctx.now_iso()):
        raise InvalidRequest("这个概念还没到复习时间")
    rated = RATINGS[RATINGS.index(rating)]
    event = MasteryEvent(str(ULID()), concept_id, "review", None, rated, None, ctx.now_iso())
    return _record(ctx, event)


def guide_concept_states(ctx: AppContext, guide: Guide) -> Mapping[str, MasteryState]:
    return states(ctx, (item.concept_id for item in guide.concepts))


def record_stance(ctx: AppContext, concept_id: str, stance: Stance) -> MasteryState:
    _require(ctx, concept_id)
    root = concept_links.canonical(ctx).get(concept_id, concept_id)
    event = MasteryEvent(str(ULID()), root, stance, None, None, None, ctx.now_iso())
    return _record(ctx, event)
