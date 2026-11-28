"""仅使用已有译文生成本地 PDF，不调用模型，不改变原件许可。"""

import hashlib
from dataclasses import asdict, dataclass
from urllib.parse import quote

from litgleaner.application.context import AppContext
from litgleaner.application.documents import load_document
from litgleaner.application.translation import cached_paragraphs, translatable_indices
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.hashing import canonical_json
from litgleaner.domain.paragraphs import paragraphs
from litgleaner.ports.store import Artifact, FullTextState
from litgleaner.ports.translated_pdf import PdfMode, PdfOverlay, TranslatedPdfRenderer


@dataclass(frozen=True)
class TranslatedPdfResult:
    paper_id: str
    mode: PdfMode
    blob_key: str
    bytes: int
    pages: int
    translated_blocks: int
    download_url: str


def _source(ctx: AppContext, paper_id: str) -> tuple[FullTextState, Artifact, bytes]:
    if ctx.store.papers.get(paper_id) is None:
        raise NotFound(f"论文不存在：{paper_id}")
    state = ctx.store.papers.get_fulltext(paper_id)
    if state is None or not state.pdf_sha256 or not state.doc_key:
        raise InvalidRequest("这篇论文还没有 PDF 和解析正文，无法导出译文")
    artifact = ctx.store.papers.get_artifact(state.pdf_sha256, "pdf")
    if artifact is None or not ctx.blobs.exists(artifact.blob_key):
        raise NotFound("原始 PDF 文件不存在，请重新获取全文")
    return state, artifact, ctx.blobs.get(artifact.blob_key)


def _license(state: FullTextState, artifact: Artifact) -> str | None:
    bases = (state.license_basis, artifact.license_basis)
    if "subscribed" in bases:
        return "subscribed"
    return next(
        (basis for basis in bases if basis not in {None, "open"}),
        state.license_basis or artifact.license_basis,
    )


def _overlays(ctx: AppContext, paper_id: str, doc_key: str, pages: int) -> tuple[PdfOverlay, ...]:
    blocks = load_document(ctx, doc_key).blocks
    wanted = translatable_indices(blocks, ctx.settings.reading_language)
    cached = cached_paragraphs(ctx, paper_id, paragraphs(blocks, wanted))
    result: list[PdfOverlay] = []
    for index, block in enumerate(blocks):
        found = cached.get(index)
        box = block.bbox
        if found is None or not found.sentences or box is None or not 0 <= block.page < pages:
            continue
        x0, y0, x1, y1 = box
        if not (0 <= x0 < x1 <= 1000 and 0 <= y0 < y1 <= 1000):
            continue
        text = " ".join(found.sentences).strip()
        if text:
            result.append(PdfOverlay(block.page, box, text))
    return tuple(result)


def export_pdf(
    ctx: AppContext, paper_id: str, mode: PdfMode, renderer: TranslatedPdfRenderer
) -> TranslatedPdfResult:
    if mode not in {"translated", "bilingual"}:
        raise InvalidRequest("不支持的 PDF 导出模式")
    state, source_artifact, source = _source(ctx, paper_id)
    pages = renderer.page_count(source)
    overlays = _overlays(ctx, paper_id, state.doc_key or "", pages)
    basis = _license(state, source_artifact)
    fingerprint = canonical_json(
        {
            "source": hashlib.sha256(source).hexdigest(),
            "mode": mode,
            "license": basis,
            "overlays": [asdict(item) for item in overlays],
            "renderer": renderer.version,
        }
    )
    digest = hashlib.sha256(fingerprint.encode()).hexdigest()
    key = f"translated/{digest}/{state.pdf_sha256}.{mode}.pdf"
    if ctx.blobs.exists(key):
        content = ctx.blobs.get(key)
    else:
        content = renderer.render(source, overlays, mode, digest)
        ctx.blobs.put(key, content)
    sha256 = hashlib.sha256(content).hexdigest()
    with ctx.store.atomic():
        ctx.store.papers.add_artifact(
            Artifact(sha256, "translated_pdf", key, len(content), renderer.version, basis),
            ctx.now_iso(),
        )
    return TranslatedPdfResult(
        paper_id,
        mode,
        key,
        len(content),
        pages * (2 if mode == "bilingual" else 1),
        len(overlays),
        f"/api/papers/{quote(paper_id, safe='')}/translated-pdf?mode={mode}",
    )
