from typing import Any, Literal

from fastapi import FastAPI, Response

from litgleaner.application import principle
from litgleaner.domain.errors import InvalidRequest
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import RequestBody


class PrincipleBody(RequestBody):
    plan_hash: str
    mode: Literal["code", "image_gif"]


class PrincipleSettingBody(RequestBody):
    enabled: bool


def install_principle_routes(app: FastAPI) -> None:
    @app.get("/api/settings/principle")
    def settings(ctx: Context) -> dict[str, bool]:
        return {"enabled": principle.enabled(ctx)}

    @app.put("/api/settings/principle")
    def save(ctx: Context, body: PrincipleSettingBody) -> dict[str, bool]:
        if ctx.local_settings is None:
            raise InvalidRequest("当前运行环境不支持保存设置")
        return {"enabled": ctx.local_settings.save_principle(body.enabled)}

    @app.get("/api/papers/{paper_id}/principle")
    def view(ctx: Context, paper_id: str) -> dict[str, Any]:
        return principle.view(ctx, paper_id)

    @app.post("/api/papers/{paper_id}/principle")
    def generate(ctx: Context, paper_id: str, body: PrincipleBody) -> dict[str, Any]:
        return principle.generate(ctx, paper_id, body.plan_hash, body.mode)

    @app.get("/api/papers/{paper_id}/principle/gif")
    def gif(ctx: Context, paper_id: str) -> Response:
        return Response(
            principle.gif_content(ctx, paper_id),
            media_type="image/gif",
            headers={"Content-Security-Policy": "sandbox", "Cache-Control": "no-store"},
        )
