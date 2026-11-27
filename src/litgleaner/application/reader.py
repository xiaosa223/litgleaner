"""领读器的查询和操作。本地 HTTP 接口只做协议适配，逻辑都在这里，命令行和 MCP 共用。"""

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC
from typing import Any

from litgleaner.application import corrections
from litgleaner.application.cards import card_from_dict, tier_label
from litgleaner.application.context import AppContext
from litgleaner.application.documents import document_source_format, load_document, pdf_key
from litgleaner.application.memory_admission import register
from litgleaner.application.publications import open_merger, paper_publication, user_publication
from litgleaner.application.reader_position import current_section, reading_page
from litgleaner.application.stages.archive import assessment_entries
from litgleaner.application.stages.extract import extraction_is_stale
from litgleaner.application.topics import active_topics
from litgleaner.application.translation import translatable_indices
from litgleaner.domain.document import body_start
from litgleaner.domain.errors import NotFound
from litgleaner.domain.goal_links import GoalLink
from litgleaner.domain.paper import Paper
from litgleaner.domain.reading import (
    Annotation,
    BBox,
    NewAnnotation,
    ReadingState,
    ReadingStatus,
)
from litgleaner.domain.topic import TopicGoal
from litgleaner.domain.venues import Publication
from litgleaner.ports.catalog import Recommendation, RecommendationScope

_RECENT_LIMIT = 200


@dataclass(frozen=True)
class InboxItem:
    paper_id: str
    title: str
    authors: tuple[str, ...]
    venue: str | None
    published_at: str | None
    doi: str | None
    score: int | None  # 没推送过的论文（例如手动加入待读）没有分数和主题
    tier_label: str | None
    provisional: bool
    summary: str | None
    topic_id: str | None
    topic_name: str | None
    pushed_at: str | None
    reading_status: ReadingStatus | None
    has_pdf: bool = False
    reading_page: int | None = None
    goal_links: tuple[GoalLink, ...] = ()
    quotes: tuple[str, ...] = ()
    publication: Publication | None = None
    issn: str | None = None
    current_section: str | None = None


@dataclass(frozen=True)
class TopicProfile:
    id: str
    name: str
    goals: tuple[TopicGoal, ...]


@dataclass(frozen=True)
class Inbox:
    recommended: tuple[InboxItem, ...]
    queued: tuple[InboxItem, ...]  # 待读队列
    reading: tuple[InboxItem, ...]  # 在读，最近读过的在前
    topics: tuple[TopicProfile, ...]
    recommendation_counts: Mapping[str, int]
    recommendation_total: int


@dataclass(frozen=True)
class RecommendationPage:
    items: tuple[InboxItem, ...]
    total: int


@dataclass(frozen=True)
class PaperView:
    paper_id: str
    title: str
    abstract: str | None
    authors: tuple[str, ...]
    venue: str | None
    published_at: str | None
    doi: str | None
    identifiers: Mapping[str, str]  # 全部标识符，按类型
    fulltext_status: str | None
    parse_quality: str | None
    has_pdf: bool
    has_document: bool
    extraction: Mapping[str, Any] | None
    assessments: Mapping[str, Mapping[str, Any]]
    reading: ReadingState | None
    annotations: tuple[Annotation, ...]
    extraction_stale: bool = False
    source_format: str | None = None
    publication: Publication | None = None


@dataclass(frozen=True)
class BlockView:
    index: int
    kind: str
    text: str
    page: int
    bbox: BBox | None
    caption: str | None
    translatable: bool  # 正文段落且不是中文时可以按段翻译


@dataclass(frozen=True)
class DocumentView:
    quality: str
    body_start: int  # 正文从这一块开始（第一个摘要标记），段落视图从这里显示
    blocks: tuple[BlockView, ...]


def _paper(ctx: AppContext, paper_id: str) -> Paper:
    paper = ctx.store.papers.get(paper_id)
    if paper is None:
        raise NotFound(f"论文不存在：{paper_id}")
    return paper


def _unpushed_item(
    ctx: AppContext,
    paper_id: str,
    status: ReadingStatus | None,
    state: ReadingState | None = None,
) -> InboxItem:
    paper = corrections.display(ctx, _paper(ctx, paper_id))
    aliases = {alias.scheme: alias.value for alias in ctx.store.papers.aliases_of(paper_id)}
    extraction = ctx.store.papers.get_extraction(paper_id)
    summary = extraction.data.get("summary") if extraction else None
    fulltext = ctx.store.papers.get_fulltext(paper_id)
    current_state = state if state is not None else ctx.store.reader.get_state(paper_id)
    return InboxItem(
        paper_id=paper.id,
        title=paper.title,
        authors=paper.authors,
        venue=paper.venue,
        published_at=paper.published_at,
        doi=aliases.get("doi"),
        score=None,
        tier_label=None,
        provisional=False,
        summary=summary if isinstance(summary, str) else None,
        topic_id=None,
        topic_name=None,
        pushed_at=None,
        reading_status=status,
        reading_page=reading_page(current_state),
        has_pdf=bool(fulltext and fulltext.pdf_sha256),
        publication=user_publication(ctx, paper),
        issn=paper.issn,
    )


def with_open_metrics[T: InboxItem](
    ctx: AppContext, groups: Sequence[tuple[T, ...]]
) -> tuple[tuple[T, ...], ...]:
    merge = open_merger(ctx, ((item.issn, item.publication) for group in groups for item in group))
    return tuple(
        tuple(replace(item, publication=merge(item.issn, item.publication)) for item in group)
        for group in groups
    )


def library_item(
    ctx: AppContext,
    paper_id: str,
    card_data: Mapping[str, Any] | None,
    pushed_at: str | None,
) -> InboxItem:
    state = ctx.store.reader.get_state(paper_id)
    item = _unpushed_item(ctx, paper_id, state.status if state else None, state)
    if card_data is None:
        return item
    card = card_from_dict(card_data)
    return replace(
        item,
        score=card.score,
        tier_label=card.tier_label or card.tier,
        provisional=card.provisional,
        summary=item.summary or card.summary,
        pushed_at=pushed_at,
        quotes=card.quotes,
    )


def _ranked(ctx: AppContext, topic_id: str | None = None) -> tuple[Recommendation, ...]:
    active = active_topics(ctx)
    scopes = []
    for topic in ctx.topics.values():
        if topic_id is not None and topic.id != topic_id:
            continue
        rubric = ctx.rubrics.get(topic.rubric)
        if rubric is None:
            continue
        tiers = (*(t.key for t in rubric.tiers if t.min_score > 0), rubric.provisional.tier)
        scopes.append(
            RecommendationScope(
                topic.id,
                topic.topic_hash,
                rubric.semantic_hash,
                ctx.rubric_policy_hash(rubric),
                tiers if topic.id in active else (),
            )
        )
    return ctx.store.catalog.recommendations(tuple(scopes), topic_id)


def _recommendation_item(ctx: AppContext, row: Recommendation) -> InboxItem:
    base = _unpushed_item(ctx, row.paper_id, row.status)
    topic = ctx.topics.get(row.topic_id)
    rubric = ctx.rubrics.get(topic.rubric) if topic else None
    assessment = (
        ctx.store.judgments.get_assessment(row.assessment_id) if row.assessment_id else None
    )
    evidence = assessment.evidence.values() if assessment else ()
    return replace(
        base,
        topic_id=row.topic_id,
        topic_name=topic.name if topic else row.topic_id,
        score=row.score,
        tier_label=tier_label(rubric, row.tier) if rubric and row.tier else None,
        provisional=row.provisional,
        pushed_at=row.pushed_at,
        goal_links=assessment.goal_links if assessment else (),
        quotes=tuple(
            str(item["quote"])
            for item in evidence
            if isinstance(item, Mapping) and item.get("quote") and item.get("verified")
        ),
    )


def _best_per_paper(rows: tuple[Recommendation, ...]) -> dict[str, Recommendation]:
    best: dict[str, Recommendation] = {}
    for row in rows:
        best.setdefault(row.paper_id, row)
    return best


def recommendation_page(
    ctx: AppContext, topic_id: str | None, fresh_only: bool, limit: int, offset: int
) -> RecommendationPage:
    ranked = _best_per_paper(_ranked(ctx, topic_id))
    rows = [row for row in ranked.values() if not fresh_only or row.status is None]
    items = tuple(_recommendation_item(ctx, row) for row in rows[offset : offset + limit])
    return RecommendationPage(with_open_metrics(ctx, (items,))[0], len(rows))


def inbox(ctx: AppContext, fresh_only: bool = False, limit: int = _RECENT_LIMIT) -> Inbox:
    ranked = _ranked(ctx)
    best = _best_per_paper(ranked)
    rows = [row for row in best.values() if not fresh_only or row.status is None]
    cached = {row.paper_id: _recommendation_item(ctx, row) for row in rows[:limit]}

    def listed(status: ReadingStatus) -> tuple[InboxItem, ...]:
        return tuple(
            cached.get(pid)
            or (
                _recommendation_item(ctx, best[pid])
                if pid in best
                else _unpushed_item(ctx, pid, status)
            )
            for pid in ctx.store.reader.papers_with_status(status)
        )

    topics = tuple(TopicProfile(t.id, t.name, t.goals) for t in active_topics(ctx).values())
    reading = tuple(
        replace(item, current_section=current_section(ctx, item.paper_id, item.reading_page))
        for item in listed("reading")
    )
    recommended, queued, reading = with_open_metrics(
        ctx, (tuple(cached.values()), listed("queued"), reading)
    )
    return Inbox(
        recommended,
        queued,
        reading,
        topics,
        Counter(row.topic_id for row in ranked),
        len(rows),
    )


def month_cost_usd(ctx: AppContext) -> float:
    """本月（按配置的时区）模型花费。"""
    local = ctx.clock().astimezone(ctx.settings.timezone)
    start = local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    return ctx.store.runs.llm_cost_since(start.astimezone(UTC).isoformat())


def _labeled(
    ctx: AppContext, entries: Mapping[str, Mapping[str, Any]]
) -> dict[str, dict[str, Any]]:
    """给界面显示用：加上主题名称和等级名称。主题已删除时保留编号。"""
    labeled: dict[str, dict[str, Any]] = {}
    for topic_id, entry in entries.items():
        topic = ctx.topics.get(topic_id)
        rubric = ctx.rubrics.get(topic.rubric) if topic else None
        label = tier_label(rubric, entry["tier"]) if rubric else entry["tier"]
        labeled[topic_id] = {
            **entry,
            "topic_name": topic.name if topic else topic_id,
            "tier_label": label,
            "goals": {goal.id: goal.text for goal in topic.goals} if topic else {},
        }
    return labeled


def paper_view(ctx: AppContext, paper_id: str) -> PaperView:
    paper = corrections.display(ctx, _paper(ctx, paper_id))
    aliases = {alias.scheme: alias.value for alias in ctx.store.papers.aliases_of(paper_id)}
    fulltext = ctx.store.papers.get_fulltext(paper_id)
    extraction = ctx.store.papers.get_extraction(paper_id)
    return PaperView(
        paper_id=paper.id,
        title=paper.title,
        abstract=paper.abstract,
        authors=paper.authors,
        venue=paper.venue,
        published_at=paper.published_at,
        doi=aliases.get("doi"),
        identifiers=aliases,
        fulltext_status=fulltext.status if fulltext else None,
        parse_quality=fulltext.quality if fulltext else None,
        has_pdf=bool(fulltext and fulltext.pdf_sha256),
        source_format=document_source_format(fulltext),
        has_document=bool(fulltext and fulltext.doc_key),
        extraction=extraction.data if extraction else None,
        assessments=_labeled(ctx, assessment_entries(ctx, paper_id)),
        reading=ctx.store.reader.get_state(paper_id),
        annotations=ctx.store.reader.annotations(paper_id),
        extraction_stale=extraction_is_stale(ctx, paper_id),
        publication=paper_publication(ctx, paper),
    )


def document_view(ctx: AppContext, paper_id: str) -> DocumentView | None:
    """段落视图的内容。没有解析结果时返回 None，界面只提供原版视图或摘要。"""
    _paper(ctx, paper_id)
    fulltext = ctx.store.papers.get_fulltext(paper_id)
    if fulltext is None or fulltext.doc_key is None:
        return None
    document = load_document(ctx, fulltext.doc_key)
    allowed = translatable_indices(document.blocks, ctx.settings.reading_language)
    blocks = tuple(
        BlockView(index, b.kind, b.text, b.page, b.bbox, b.caption, index in allowed)
        for index, b in enumerate(document.blocks)
    )
    return DocumentView(document.quality, body_start(document.blocks), blocks)


def pdf_content(ctx: AppContext, paper_id: str) -> bytes:
    _paper(ctx, paper_id)
    fulltext = ctx.store.papers.get_fulltext(paper_id)
    if fulltext is None or fulltext.pdf_sha256 is None:
        raise NotFound(f"这篇论文没有 PDF：{paper_id}")
    return ctx.blobs.get(pdf_key(fulltext.pdf_sha256))


def set_reading_state(
    ctx: AppContext, paper_id: str, status: ReadingStatus, position: dict[str, Any] | None
) -> None:
    _paper(ctx, paper_id)
    with ctx.store.atomic():
        ctx.store.reader.set_state(paper_id, status, position, ctx.now_iso())
        register(ctx, paper_id)


def add_annotation(ctx: AppContext, item: NewAnnotation) -> Annotation:
    _paper(ctx, item.paper_id)
    with ctx.store.atomic():
        result = ctx.store.reader.add_annotation(item, ctx.now_iso())
        register(ctx, item.paper_id)
        return result


def edit_annotation(ctx: AppContext, annotation_id: str, body: str | None) -> None:
    if not ctx.store.reader.update_annotation(annotation_id, body, ctx.now_iso()):
        raise NotFound(f"批注不存在：{annotation_id}")


def remove_annotation(ctx: AppContext, annotation_id: str) -> None:
    if not ctx.store.reader.delete_annotation(annotation_id, ctx.now_iso()):
        raise NotFound(f"批注不存在：{annotation_id}")
