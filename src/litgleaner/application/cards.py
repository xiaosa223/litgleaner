"""把判断结果组装成推送卡片和归档条目。"""

from collections.abc import Mapping
from dataclasses import asdict
from typing import Any, Literal

from litgleaner.application.context import AppContext
from litgleaner.domain.digest import (
    DigestGoalLink,
    DigestQuote,
    MatchedTopic,
    PaperCard,
    strip_urls,
)
from litgleaner.domain.rubric import Rubric
from litgleaner.ports.store import ScoredAssessment


def _goals(ctx: AppContext, scored: ScoredAssessment) -> tuple[DigestGoalLink, ...]:
    topic = ctx.topics.get(scored.assessment.topic_id)
    goals = {goal.id: goal.text for goal in topic.goals} if topic else {}
    return tuple(
        DigestGoalLink(link.goal_id, goals[link.goal_id], strip_urls(link.reuse) or "")
        for link in scored.assessment.goal_links
        if link.goal_id in goals
    )


def _quotes(scored: ScoredAssessment) -> tuple[DigestQuote, ...]:
    evidence = (
        DigestQuote(strip_urls(str(item["quote"])) or "", _display_page(item.get("page")))
        for item in scored.assessment.evidence.values()
        if isinstance(item, Mapping) and item.get("quote") and item.get("verified")
    )
    goals = (
        DigestQuote(strip_urls(link.quote) or "", link.page + 1 if link.page is not None else None)
        for link in scored.assessment.goal_links
        if link.verified and link.quote
    )
    return tuple(dict.fromkeys((*goals, *evidence)))


def _display_page(page: object) -> int | None:
    return page + 1 if isinstance(page, int) and not isinstance(page, bool) and page >= 0 else None


def _access(ctx: AppContext, paper_id: str) -> Literal["oa", "campus", "missing"]:
    state = ctx.store.papers.get_fulltext(paper_id)
    if state is None or state.status not in {"available", "parsed"}:
        return "missing"
    if state.license_basis == "subscribed":
        return "campus"
    return "oa" if state.license_basis == "open" else "missing"


def _limitation_text(item: Mapping[str, Any]) -> str:
    text = strip_urls(str(item["text"])) or ""
    if item.get("source") == "inferred":
        text = f"{text}（AI 推断）"
    elif not item.get("verified"):
        text = f"{text}（未核实）"
    return text


def tier_label(rubric: Rubric, tier: str) -> str:
    labels = {item.key: item.label for item in rubric.tiers}
    return labels.get(tier, "需要全文" if tier == rubric.provisional.tier else tier)


def _dimension_labels(rubric: Rubric, keys: tuple[str, ...]) -> tuple[str, ...]:
    labels = {dim.key: dim.label for dim in rubric.dimensions}
    return tuple(labels.get(key, key) for key in keys)


def _matched_topics(ctx: AppContext, paper_id: str) -> tuple[MatchedTopic, ...]:
    current = {
        topic_id
        for topic_id, topic_hash in ctx.store.judgments.relevant_topics(paper_id)
        if (topic := ctx.topics.get(topic_id)) is not None and topic.topic_hash == topic_hash
    }
    return tuple(MatchedTopic(topic_id, ctx.topics[topic_id].name) for topic_id in sorted(current))


def build_card(
    ctx: AppContext, scored: ScoredAssessment, rubric: Rubric, *, upgraded: bool = False
) -> dict[str, Any]:
    paper_id = scored.assessment.paper_id
    paper = ctx.store.papers.get(paper_id)
    if paper is None:
        raise ValueError(f"论文不存在：{paper_id}")
    extraction = ctx.store.papers.get_extraction(paper_id)
    data: Mapping[str, Any] = extraction.data if extraction else {}
    fulltext = ctx.store.papers.get_fulltext(paper_id)
    aliases = {alias.scheme: alias.value for alias in ctx.store.papers.aliases_of(paper_id)}
    quotes = _quotes(scored)
    card = PaperCard(
        paper_id=paper.id,
        title=paper.title,
        authors=paper.authors,
        venue=paper.venue,
        published_at=paper.published_at,
        doi=aliases.get("doi"),
        score=scored.score,
        tier=scored.tier,
        tier_label=tier_label(rubric, scored.tier),
        provisional=scored.provisional,
        summary=strip_urls(data.get("summary")),
        conclusion=strip_urls(data.get("conclusion")),
        limitations=tuple(_limitation_text(item) for item in data.get("limitations", ())),
        innovation=strip_urls(data.get("innovation")),
        abstract=paper.abstract,
        quotes=tuple(item.quote for item in quotes),
        fulltext_used=scored.assessment.fulltext_used,
        parse_quality=fulltext.quality if fulltext else None,
        undetermined=_dimension_labels(rubric, scored.undetermined),
        upgraded=upgraded,
        matched_topics=_matched_topics(ctx, paper_id),
        goal_links=_goals(ctx, scored),
        sourced_quotes=quotes,
        fulltext_access=_access(ctx, paper_id),
    )
    return asdict(card)


def card_from_dict(data: Mapping[str, Any]) -> PaperCard:
    return PaperCard(
        **{
            **data,
            "authors": tuple(data["authors"]),
            "limitations": tuple(data["limitations"]),
            "quotes": tuple(data["quotes"]),
            "undetermined": tuple(data.get("undetermined", ())),
            "matched_topics": tuple(
                item if isinstance(item, MatchedTopic) else MatchedTopic(**item)
                for item in data.get("matched_topics", ())
            ),
            "goal_links": tuple(
                item if isinstance(item, DigestGoalLink) else DigestGoalLink(**item)
                for item in data.get("goal_links", ())
            ),
            "sourced_quotes": tuple(
                item if isinstance(item, DigestQuote) else DigestQuote(**item)
                for item in data.get("sourced_quotes", ())
            ),
        }
    )
