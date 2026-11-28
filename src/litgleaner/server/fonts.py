from fastapi import FastAPI, Request, Response

from litgleaner.infra.cjk_fonts import load_cjk_font

CJK_FONT_PATH = "/api/fonts/cjk-fallback"
FONT_CACHE_CONTROL = "private, max-age=86400"


def install_font_routes(app: FastAPI) -> None:
    @app.api_route(CJK_FONT_PATH, methods=["GET", "HEAD"])
    def cjk_font(request: Request) -> Response:
        font = load_cjk_font()
        if font is None:
            return Response(status_code=204)
        content, media_type = font
        return Response(
            content=b"" if request.method == "HEAD" else content,
            media_type=media_type,
            headers={"Cache-Control": FONT_CACHE_CONTROL},
        )
