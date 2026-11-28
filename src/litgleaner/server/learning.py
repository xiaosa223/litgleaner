"""导读、回答卡片、掌握程度和复习的接口（第 12.7 节）。调用模型的操作都需要用户显式确认。"""

from dataclasses import dataclass
from typing import Literal

from fastapi import FastAPI, Query
from pydantic import Field

from litgleaner.application import (
    answers,
    concept_detail,
    concept_links,
    concept_notes,
    guide,
    knowledge_pending,
    learning,
    personal_knowledge,
    review_recall,
    review_session,
)
from litgleaner.domain.concept_note import MAX_NOTE_LENGTH, ConceptNoteView
from litgleaner.domain.errors import NotFound
from litgleaner.domain.mastery import MasteryState
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import _Body


class GuideBody(_Body):
    plan_hash: str = Field(min_length=1, max_length=200)


class AnswerBody(_Body):
    question_index: int = Field(ge=0, le=2)
    text: str = Field(min_length=1, max_length=2000)
    evaluate: bool = True


class WrongBody(_Body):
    reason: str = Field(default="", max_length=500)


class LevelBody(_Body):
    level: int = Field(ge=0, le=3)


class DecisionBody(_Body):
    target: str = Field(min_length=1, max_length=100)
    decision: Literal["confirmed", "rejected"]


class ReviewBody(_Body):
    rating: Literal["remembered", "fuzzy", "forgot"]
    card_id: str | None = Field(default=None, min_length=1, max_length=100)


class RecallBody(_Body):
    text: str = Field(min_length=1, max_length=2000)
    review_key: str = Field(min_length=1, max_length=200)


class StanceBody(_Body):
    stance: Literal["track", "dismiss"]


class ConceptNoteBody(_Body):
    body: str = Field(max_length=MAX_NOTE_LENGTH)


@dataclass(frozen=True)
class Dismissed:
    dismissed: int


@dataclass(frozen=True)
class GuidePage:
    view: guide.GuideView
    cards: tuple[answers.CardView, ...]
    evaluate_configured: bool
    evaluate_estimated_usd: float | None


def _page(ctx: Context, paper_id: str) -> GuidePage:
    if ctx.store.papers.get(paper_id) is None:
        raise NotFound("论文不存在")
    view = guide.view(ctx, paper_id)
    cards = answers.cards(ctx, paper_id, view.guide.id) if view.guide else ()
    return GuidePage(
        view,
        cards,
        answers.TASK in ctx.llm.routes,
        ctx.store.runs.average_llm_cost(answers.TASK),
    )


def install_learning_routes(app: FastAPI) -> None:
    _install_guide(app)
    _install_knowledge(app)


def _install_guide(app: FastAPI) -> None:
    @app.get("/api/papers/{paper_id}/guide")
    def read_guide(ctx: Context, paper_id: str) -> GuidePage:
        return _page(ctx, paper_id)

    @app.post("/api/papers/{paper_id}/guide", status_code=202)
    def generate_guide(ctx: Context, paper_id: str, body: GuideBody) -> GuidePage:
        guide.queue(ctx, paper_id, body.plan_hash)
        return _page(ctx, paper_id)

    @app.post("/api/papers/{paper_id}/guide/{guide_id}/answers", status_code=201)
    def submit_answer(ctx: Context, paper_id: str, guide_id: str, body: AnswerBody) -> GuidePage:
        answers.submit(
            ctx, paper_id, guide_id, body.question_index, body.text, evaluate=body.evaluate
        )
        return _page(ctx, paper_id)

    @app.post("/api/papers/{paper_id}/answers/{card_id}/evaluate", status_code=202)
    def evaluate(ctx: Context, paper_id: str, card_id: str) -> GuidePage:
        answers.evaluate(ctx, paper_id, card_id)
        return _page(ctx, paper_id)

    @app.post("/api/papers/{paper_id}/answers/{card_id}/wrong", status_code=204)
    def mark_wrong(ctx: Context, paper_id: str, card_id: str, body: WrongBody) -> None:
        answers.mark_wrong(ctx, paper_id, card_id, body.reason)


def _install_knowledge(app: FastAPI) -> None:
    _install_personal(app)
    _install_notes(app)

    @app.post("/api/knowledge/concepts/{concept_id}/level")
    def set_level(ctx: Context, concept_id: str, body: LevelBody) -> MasteryState:
        return learning.set_level(ctx, concept_id, body.level)

    @app.post("/api/knowledge/concepts/{concept_id}/stance")
    def stance(ctx: Context, concept_id: str, body: StanceBody) -> knowledge_pending.ConceptState:
        return knowledge_pending.stance(ctx, concept_id, body.stance)

    @app.post("/api/knowledge/papers/{paper_id}/dismiss-pending")
    def dismiss_pending(ctx: Context, paper_id: str) -> Dismissed:
        return Dismissed(knowledge_pending.dismiss_pending(ctx, paper_id))

    @app.post("/api/knowledge/pending/dismiss-all")
    def dismiss_all_pending(ctx: Context) -> Dismissed:
        return Dismissed(knowledge_pending.dismiss_all_pending(ctx))

    @app.post("/api/knowledge/concepts/{concept_id}/review")
    def review(ctx: Context, concept_id: str, body: ReviewBody) -> MasteryState:
        if body.card_id is not None:
            return review_recall.rate(ctx, concept_id, body.card_id, body.rating)
        return learning.review(ctx, concept_id, body.rating)

    @app.post("/api/knowledge/concepts/{concept_id}/recall", status_code=201)
    def save_recall(ctx: Context, concept_id: str, body: RecallBody) -> review_recall.RecallView:
        return review_session.save_recall(ctx, concept_id, body.review_key, body.text)

    @app.get("/api/knowledge/recalls/{card_id}")
    def recall(ctx: Context, card_id: str) -> review_recall.RecallView:
        return review_recall.view(ctx, review_recall.require(ctx, card_id))

    @app.post("/api/knowledge/recalls/{card_id}/evaluate", status_code=202)
    def evaluate_recall(ctx: Context, card_id: str) -> review_recall.RecallView:
        return review_recall.evaluate(ctx, card_id)

    @app.get("/api/knowledge/review")
    def review_queue(ctx: Context) -> review_session.ReviewSession:
        return review_session.session(ctx)

    @app.get("/api/knowledge/merges")
    def merges(ctx: Context) -> tuple[concept_links.MergeView, ...]:
        return concept_detail.personal_merges(ctx)

    @app.post("/api/knowledge/decisions", status_code=204)
    def decide(ctx: Context, body: DecisionBody) -> None:
        concept_links.decide(ctx, body.target, body.decision)


def _install_personal(app: FastAPI) -> None:
    @app.get("/api/knowledge/summary")
    def summary(ctx: Context) -> review_session.ReviewSummary:
        return review_session.summary(ctx)

    @app.get("/api/knowledge/mine")
    def mine(
        ctx: Context,
        *,
        status: Literal["all", "learning", "mastered", "dismissed"] = "all",
        group: Literal["recent", "paper", "kind"] = "recent",
        q: str = Query(default="", max_length=500),
        limit: int = Query(default=50, ge=1, le=personal_knowledge.MAX_LIMIT),
        offset: int = Query(default=0, ge=0),
    ) -> personal_knowledge.MyConceptsPage:
        return personal_knowledge.my_concepts(
            ctx, status=status, group=group, query=q, limit=limit, offset=offset
        )

    @app.get("/api/knowledge/pending")
    def pending(
        ctx: Context,
        limit: int = Query(default=5, ge=1, le=knowledge_pending.MAX_PAPERS),
        offset: int = Query(default=0, ge=0),
    ) -> knowledge_pending.PendingPage:
        return knowledge_pending.pending(ctx, limit=limit, offset=offset)

    @app.get("/api/knowledge/concepts/{concept_id}/personal")
    def personal(ctx: Context, concept_id: str) -> concept_detail.PersonalDetail:
        return concept_detail.detail(ctx, concept_id)

    @app.get("/api/papers/{paper_id}/concept-states")
    def paper_states(
        ctx: Context, paper_id: str
    ) -> tuple[knowledge_pending.PaperConceptState, ...]:
        return knowledge_pending.paper_states(ctx, paper_id)


def _install_notes(app: FastAPI) -> None:
    @app.get("/api/knowledge/concepts/{concept_id}/note")
    def get_note(ctx: Context, concept_id: str) -> ConceptNoteView:
        return concept_notes.get(ctx, concept_id)

    @app.put("/api/knowledge/concepts/{concept_id}/note")
    def save_note(ctx: Context, concept_id: str, body: ConceptNoteBody) -> ConceptNoteView:
        return concept_notes.save(ctx, concept_id, body.body)
