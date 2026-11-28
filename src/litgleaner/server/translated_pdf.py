"""本地译文 PDF 生成与下载。"""

from fastapi import FastAPI, Response

from litgleaner.application.translated_pdf import TranslatedPdfResult, export_pdf
from litgleaner.infra.translated_pdf import VectorTranslatedPdfRenderer
from litgleaner.ports.translated_pdf import PdfMode
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import _Body


class TranslatedPdfBody(_Body):
    mode: PdfMode


def install_translated_pdf_routes(app: FastAPI) -> None:
    renderer = VectorTranslatedPdfRenderer()

    @app.post("/api/papers/{paper_id}/translated-pdf")
    def generate(ctx: Context, paper_id: str, body: TranslatedPdfBody) -> TranslatedPdfResult:
        return export_pdf(ctx, paper_id, body.mode, renderer)

    @app.get("/api/papers/{paper_id}/translated-pdf")
    def download(ctx: Context, paper_id: str, mode: PdfMode = "bilingual") -> Response:
        result = export_pdf(ctx, paper_id, mode, renderer)
        return Response(
            ctx.blobs.get(result.blob_key),
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="litgleaner-{mode}.pdf"',
                "Content-Security-Policy": "sandbox",
            },
        )
