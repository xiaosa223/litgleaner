"""阅读位置和当前章节的只读投影。"""

from collections.abc import Mapping

from litgleaner.application.context import AppContext
from litgleaner.application.documents import load_document
from litgleaner.domain.reading import ReadingState


def reading_page(state: ReadingState | None) -> int | None:
    page = state.position.get("page") if state and isinstance(state.position, Mapping) else None
    return page if isinstance(page, int) and not isinstance(page, bool) and page >= 0 else None


def current_section(ctx: AppContext, paper_id: str, page: int | None) -> str | None:
    if page is None:
        return None
    state = ctx.store.papers.get_fulltext(paper_id)
    if state is None or not state.doc_key or not ctx.blobs.exists(state.doc_key):
        return None
    document = load_document(ctx, state.doc_key)
    return next(
        (
            block.text.strip()
            for block in reversed(document.blocks)
            if block.kind == "heading" and block.page <= page and block.text.strip()
        ),
        None,
    )
