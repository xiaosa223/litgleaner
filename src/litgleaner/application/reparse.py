"""解析器升级后的显式重新解析（ADR 0029）。

只处理当前解析器（标识中 @ 之前相同）的旧版本产物，不把其他解析器的结果换成当前解析器。
排队就是把全文状态退回 `available`，由 `parse` 阶段照常处理：零模型费用，
译文按原文哈希复用，提取和评估按指纹标为过期、不自动重做。
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from litgleaner.application.context import AppContext
from litgleaner.application.documents import document_parser_slug, parser_slug, structured_parser
from litgleaner.ports.store import FullTextState


@dataclass(frozen=True)
class ReparseItem:
    paper_id: str
    doc_key: str


def _outdated(ctx: AppContext, state: FullTextState | None) -> bool:
    if state is None or state.status != "parsed" or not state.doc_key or not state.pdf_sha256:
        return False
    if structured_parser(ctx, state) is not None:
        return False
    current = ctx.parser.parser_id
    family = parser_slug(f"{current.split('@', 1)[0]}@")
    produced = document_parser_slug(state.doc_key)
    return produced.startswith(family) and produced != parser_slug(current)


def outdated(ctx: AppContext, paper_ids: Sequence[str] = ()) -> list[ReparseItem]:
    """当前解析器的旧版本解析过的论文；只读。"""
    candidates = paper_ids or ctx.store.papers.papers_with_fulltext_status("parsed")
    states = [ctx.store.papers.get_fulltext(paper_id) for paper_id in candidates]
    return [
        ReparseItem(state.paper_id, state.doc_key or "")
        for state in states
        if state is not None and _outdated(ctx, state)
    ]


def queue(ctx: AppContext, items: Sequence[ReparseItem]) -> list[ReparseItem]:
    """把仍是旧版本的论文退回待解析；预览之后状态变了的跳过。"""
    queued: list[ReparseItem] = []
    now = ctx.now_iso()
    with ctx.store.atomic():
        for item in items:
            state = ctx.store.papers.get_fulltext(item.paper_id)
            if state is None or state.doc_key != item.doc_key or not _outdated(ctx, state):
                continue
            ctx.store.papers.save_fulltext(replace(state, status="available"), now)
            queued.append(item)
    return queued
