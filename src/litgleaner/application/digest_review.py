"""周回顾只读既有事实；模型文字必须引用本次发送的论文。"""

import json
from collections.abc import Mapping
from datetime import datetime, timedelta
from typing import Any

from litgleaner.application import digest_metadata, learning, review_recall, review_session
from litgleaner.application.context import AppContext
from litgleaner.domain.digest import ReviewDigest, ReviewRecall, ReviewStatement, strip_urls
from litgleaner.domain.errors import LitGleanerError
from litgleaner.domain.language import language_name
from litgleaner.domain.routing import Route
from litgleaner.domain.topic import Topic
from litgleaner.ports.export import TopicExportQuery, TopicExportSnapshot
from litgleaner.ports.store import ScoredAssessment

_SCHEMA: Mapping[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["statements"],
    "properties": {
        "statements": {
            "type": "array",
            "maxItems": 12,
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["text", "paper_ids"],
                "properties": {
                    "text": {"type": "string", "minLength": 1, "maxLength": 1200},
                    "paper_ids": {
                        "type": "array",
                        "minItems": 1,
                        "uniqueItems": True,
                        "items": {"type": "string", "minLength": 1},
                    },
                },
            },
        }
    },
}


def snapshot(ctx: AppContext, topic: Topic) -> TopicExportSnapshot:
    rubric = ctx.rubrics[topic.rubric]
    return ctx.store.topic_export_snapshot(
        TopicExportQuery(
            topic.id, topic.topic_hash, rubric.semantic_hash, ctx.rubric_policy_hash(rubric)
        )
    )


def overdue(ctx: AppContext, route: Route, topic: Topic) -> tuple[ScoredAssessment, ...]:
    facts = snapshot(ctx, topic)
    cutoff = ctx.clock() - timedelta(days=7)
    chosen = sorted(
        (
            state
            for state in facts.reading.values()
            if state.status == "queued"
            and datetime.fromisoformat(state.updated_at) < cutoff
            and state.paper_id in facts.scores
            and facts.scores[state.paper_id].tier == "must_read"
        ),
        key=lambda state: (state.updated_at, state.paper_id),
    )
    return tuple(facts.scores[state.paper_id] for state in chosen[: route.limit])


def _progress(
    ctx: AppContext, topic: Topic, route: Route, facts: TopicExportSnapshot
) -> dict[str, list[dict[str, Any]]]:
    since = ctx.clock() - timedelta(days=7)
    pushed: dict[str, dict[str, Any]] = {}
    for item in ctx.store.outputs.pushes_since(since.isoformat(), topic.id, route.channel):
        if digest_metadata.load(ctx, item.digest_id).kind != "review":
            pushed.setdefault(
                item.paper_id,
                {
                    "paper_id": item.paper_id,
                    "title": item.card["title"],
                    "summary": item.card.get("summary"),
                },
            )
    papers = {paper.id: paper for paper in facts.papers}
    read = [
        {
            "paper_id": state.paper_id,
            "title": papers[state.paper_id].title,
            "summary": facts.extractions[state.paper_id].data.get("summary")
            if state.paper_id in facts.extractions
            else None,
        }
        for state in facts.reading.values()
        if state.status == "read" and datetime.fromisoformat(state.updated_at) >= since
    ]
    return {"pushed": list(pushed.values()), "read": read}


def _statements(
    ctx: AppContext, progress: dict[str, list[dict[str, Any]]]
) -> tuple[ReviewStatement, ...]:
    sent_ids = {item["paper_id"] for group in progress.values() for item in group}
    if "review" not in ctx.llm.routes or not sent_ids:
        return ()
    try:
        result = ctx.llm.call(
            "review",
            {"output_language": language_name(ctx.settings.reading_language)},
            json.dumps(progress, ensure_ascii=False),
            _SCHEMA,
        )
    except LitGleanerError:
        return ()
    return tuple(
        ReviewStatement(strip_urls(item["text"]) or "", tuple(item["paper_ids"]))
        for item in result.data["statements"]
        if item["paper_ids"] and set(item["paper_ids"]) <= sent_ids
    )


def _recalls(ctx: AppContext, facts: TopicExportSnapshot, limit: int) -> tuple[ReviewRecall, ...]:
    paper_ids = {paper.id for paper in facts.papers}
    answers = learning.answers_by_concept(ctx)
    items = []
    for item in review_session.session(ctx).items:
        relevant = [
            answer for answer in answers.get(item.concept_id, ()) if answer.paper_id in paper_ids
        ]
        latest = max(relevant, key=lambda answer: (answer.created_at, answer.card_id), default=None)
        sources = {o.paper_id for o in ctx.store.knowledge.occurrences(item.concept_id)}
        if not (sources & paper_ids) and latest is None:
            continue
        source = item.prompt.source or item.prompt.definition
        paper_id = latest.paper_id if latest else source.paper_id if source else None
        paper = ctx.store.papers.get(paper_id) if paper_id else None
        items.append(
            ReviewRecall(
                item.concept_id,
                item.name,
                strip_urls(
                    review_recall.recall_question(ctx, item.concept_id, item.name, item.prompt).text
                ),
                strip_urls(latest.text) if latest else None,
                paper_id,
                paper.title if paper else None,
            )
        )
    return tuple(items[:limit])


def build(
    ctx: AppContext, route: Route, topic: Topic, found: tuple[ScoredAssessment, ...]
) -> ReviewDigest:
    facts = snapshot(ctx, topic)
    progress = _progress(ctx, topic, route, facts)
    return ReviewDigest(
        pushed_count=len(progress["pushed"]),
        read_count=len(progress["read"]),
        overdue_ids=tuple(item.assessment.paper_id for item in found),
        statements=_statements(ctx, progress),
        recalls=_recalls(ctx, facts, route.limit),
    )
