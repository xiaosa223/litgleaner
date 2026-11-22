from dataclasses import dataclass

from litgleaner.application.context import AppContext
from litgleaner.application.documents import load_document
from litgleaner.application.qa_context import page_text
from litgleaner.domain import correction
from litgleaner.domain.canvas import Canvas, CanvasChecks, CanvasEdge, CanvasNode, checks
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.evidence import verify_quote
from litgleaner.domain.paper import Paper
from litgleaner.domain.reading import ReadingStatus


@dataclass(frozen=True)
class PaperBrief:
    paper_id: str
    title: str
    year: int | None
    venue: str | None
    authors: tuple[str, ...]
    reading_status: ReadingStatus | None
    has_pdf: bool
    abstract: str | None


@dataclass(frozen=True)
class CanvasCitation:
    citing_paper_id: str
    cited_paper_id: str


@dataclass(frozen=True)
class CanvasView:
    canvas: Canvas
    nodes: tuple[CanvasNode, ...]
    edges: tuple[CanvasEdge, ...]
    papers: tuple[PaperBrief, ...]
    citations: tuple[CanvasCitation, ...]
    checks: CanvasChecks


def _paper_brief(paper: Paper, status: ReadingStatus | None, has_pdf: bool) -> PaperBrief:
    year = (paper.published_at or "")[:4]
    return PaperBrief(
        paper.id,
        paper.title,
        int(year) if year.isascii() and year.isdecimal() else None,
        paper.venue,
        paper.authors[:3],
        status,
        has_pdf,
        paper.abstract,
    )


def _paper_briefs(ctx: AppContext, nodes: tuple[CanvasNode, ...]) -> tuple[PaperBrief, ...]:
    paper_ids = dict.fromkeys(node.paper_id for node in nodes if node.paper_id is not None)
    papers = ctx.store.papers.get_many(paper_ids)
    readings = ctx.store.reader.states_of(papers)
    fulltexts = ctx.store.papers.fulltexts_of(papers)
    corrections = ctx.store.corrections.latest(papers)
    return tuple(
        _paper_brief(
            correction.apply(papers[pid], corrections.get(pid, {})),
            readings[pid].status if pid in readings else None,
            pid in fulltexts and bool(fulltexts[pid].pdf_sha256),
        )
        for pid in paper_ids
        if pid in papers
    )


def build_view(ctx: AppContext, canvas: Canvas) -> CanvasView:
    repo = ctx.store.canvases
    nodes, edges = repo.nodes(canvas.id), repo.edges(canvas.id)
    return CanvasView(
        canvas,
        nodes,
        edges,
        _paper_briefs(ctx, nodes),
        tuple(CanvasCitation(source, target) for source, target in repo.citation_pairs(canvas.id)),
        checks(nodes, edges),
    )


def _page_source(ctx: AppContext, paper_id: str, page: int | None) -> str:
    state = ctx.store.papers.get_fulltext(paper_id)
    if page is None or state is None or state.doc_key is None:
        return ""
    try:
        return page_text(load_document(ctx, state.doc_key), page)
    except (FileNotFoundError, KeyError, ValueError):
        return ""


def require_paper(ctx: AppContext, paper_id: str) -> Paper:
    paper = ctx.store.papers.get(paper_id)
    if paper is None:
        raise NotFound(f"论文不存在：{paper_id}")
    return paper


def verify_excerpt(ctx: AppContext, node: CanvasNode) -> None:
    if node.paper_id is None:
        raise InvalidRequest("请指定论文")
    paper = require_paper(ctx, node.paper_id)
    source = (
        (paper.abstract or "")
        if node.excerpt_source == "abstract"
        else _page_source(ctx, node.paper_id, node.page)
    )
    if not verify_quote(node.quote, source):
        raise InvalidRequest("摘句和原文对不上")
