from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from typing import Any

from fastapi import FastAPI, Response
from fastapi.responses import JSONResponse

from litgleaner.application import principle, principle_jobs
from litgleaner.domain.errors import InvalidRequest
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import RequestBody


class PrincipleBody(RequestBody):
    plan_hash: str
    mode: principle.PrincipleMode


class PrincipleSettingBody(RequestBody):
    enabled: bool


def install_principle_routes(
    app: FastAPI,
    wake_interactive: Callable[[], None] | None,
    interactive_lock: Callable[[], AbstractContextManager[bool]] | None,
) -> None:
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
        return principle_jobs.view(ctx, paper_id)

    @app.post("/api/papers/{paper_id}/principle", status_code=202)
    def generate(
        ctx: Context, paper_id: str, body: PrincipleBody, response: Response
    ) -> dict[str, Any]:
        result = principle_jobs.queue(ctx, paper_id, body.plan_hash, body.mode)
        if result["jobs"][body.mode] == "ready":
            response.status_code = 200
        elif wake_interactive is not None:
            wake_interactive()
        return result

    @app.post("/api/papers/{paper_id}/principle/cancel", response_model=None)
    def cancel(ctx: Context, paper_id: str, body: PrincipleBody) -> dict[str, Any] | JSONResponse:
        with interactive_lock() if interactive_lock else nullcontext(True) as acquired:
            if not acquired:
                return JSONResponse({"code": "principle_busy", "detail": "交互任务正在执行"}, 409)
            principle_jobs.cancel(ctx, paper_id, body.plan_hash, body.mode)
        return principle_jobs.view(ctx, paper_id)

    @app.get("/api/papers/{paper_id}/principle/gif")
    def gif(ctx: Context, paper_id: str) -> Response:
        return Response(
            principle.gif_content(ctx, paper_id),
            media_type="image/gif",
            headers={"Content-Security-Policy": "sandbox", "Cache-Control": "no-store"},
        )
