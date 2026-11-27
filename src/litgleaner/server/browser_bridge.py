"""Bearer-authenticated extension routes and session-authenticated controls."""

from collections.abc import Callable
from dataclasses import asdict
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Query, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from litgleaner.application.acquire_ops import preview_missing, retry_missing
from litgleaner.application.context import AppContext
from litgleaner.application.inbox import verify_browser_pdf
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.ports.browser_bridge import BrowserBridge, BrowserBridgeStatus
from litgleaner.server.runtime import Context
from litgleaner.server.security import MAX_UPLOAD_BYTES, LocalSecurity


class _Result(BaseModel):
    status: Literal["attention", "not_found"]
    reason: str = Field(min_length=1, max_length=120)


class _Settings(BaseModel):
    proxy_url_template: str | None = None
    wait_when_disconnected: bool | None = None


class _Retry(BaseModel):
    topic_id: str | None = None


def _complete(ctx: AppContext, bridge: BrowserBridge, task_id: str, content: bytes) -> None:
    task = bridge.get_task(task_id)
    if task is None:
        raise HTTPException(404, "浏览器任务已结束")
    try:
        verify_browser_pdf(ctx, task.paper_id, task.doi, content)
    except (InvalidRequest, NotFound) as error:
        bridge.fail_task(task_id, status="not_found", reason="verify")
        raise HTTPException(422, str(error)) from error
    if not bridge.complete_pdf(task_id, content):
        raise HTTPException(404, "浏览器任务已结束")


def _extension_routes(bridge: BrowserBridge, security: LocalSecurity) -> APIRouter:
    def authorize(request: Request) -> None:
        if not security.host_ok(request.headers.get("host")):
            raise HTTPException(400, "Host 不被允许")
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        if scheme.lower() != "bearer" or not bridge.verify_token(token):
            raise HTTPException(401, "浏览器桥接令牌无效")

    router = APIRouter(dependencies=[Depends(authorize)])

    @router.get("/next")
    def next_task(
        wait: Annotated[float, Query(ge=0, allow_inf_nan=False)] = 25.0,
        client: Annotated[str | None, Query(max_length=120)] = None,
    ) -> dict[str, object]:
        task, focus = bridge.poll_next(wait, client_label=client)
        return {"task": asdict(task) if task else None, "focus": focus}

    @router.post("/tasks/{task_id}/pdf")
    async def upload(task_id: str, request: Request, ctx: Context) -> dict[str, bool]:
        content = bytearray()
        async for chunk in request.stream():
            if len(content) + len(chunk) > MAX_UPLOAD_BYTES:
                raise HTTPException(413, "请求内容过大")
            content.extend(chunk)
        await run_in_threadpool(_complete, ctx, bridge, task_id, bytes(content))
        return {"ok": True}

    @router.post("/tasks/{task_id}/result")
    def result(task_id: str, body: _Result) -> dict[str, bool]:
        if not bridge.fail_task(task_id, status=body.status, reason=body.reason):
            raise HTTPException(404, "浏览器任务已结束")
        return {"ok": True}

    return router


def _control_routes(bridge: BrowserBridge, wake_batch: Callable[[], None] | None) -> APIRouter:
    router = APIRouter()

    @router.get("/status")
    def status(ctx: Context) -> dict[str, object]:
        return {**asdict(bridge.status()), "missing_count": len(preview_missing(ctx))}

    @router.get("/pair")
    def pair() -> dict[str, str]:
        if (info := bridge.pairing_info()) is None:
            raise HTTPException(503, "浏览器桥接尚未启动")
        url, token, instance_id = info
        return {"url": url, "token": token, "instance_id": instance_id}

    @router.put("/settings")
    def settings(body: _Settings) -> BrowserBridgeStatus:
        if "proxy_url_template" in body.model_fields_set:
            return bridge.configure(
                proxy_url_template=body.proxy_url_template,
                wait_when_disconnected=body.wait_when_disconnected,
            )
        return bridge.configure(wait_when_disconnected=body.wait_when_disconnected)

    @router.post("/focus")
    def focus() -> dict[str, bool]:
        return {"ok": bridge.request_focus()}

    @router.post("/retry-missing")
    def retry(ctx: Context, body: _Retry | None = None) -> dict[str, int]:
        count = retry_missing(ctx, body.topic_id if body else None)
        if wake_batch is not None:
            wake_batch()
        return {"queued": count}

    return router


def install_browser_bridge_routes(
    app: FastAPI,
    security: LocalSecurity,
    bridge: BrowserBridge,
    wake_batch: Callable[[], None] | None,
) -> None:
    for router in (_extension_routes(bridge, security), _control_routes(bridge, wake_batch)):
        app.include_router(router, prefix="/api/browser-bridge")
