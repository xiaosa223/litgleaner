from typing import cast

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import Field

from litgleaner.domain.errors import InvalidRequest
from litgleaner.ports.source_settings import (
    EmbeddingSettingsView,
    ReembedSummary,
    SourceSettingsView,
    SystemSettings,
)
from litgleaner.server.schemas import RequestBody


class SourcesBody(RequestBody):
    enabled: dict[str, bool] = Field(min_length=1, max_length=64)


class EmptyBody(RequestBody):
    pass


_EMPTY = EmptyBody()


def _system_settings(request: Request) -> SystemSettings:
    settings = cast(SystemSettings | None, getattr(request.app.state, "system_settings", None))
    if settings is None:
        raise InvalidRequest("当前运行方式暂不支持在界面里修改系统设置")
    return settings


def install_system_settings_routes(app: FastAPI) -> None:
    @app.get("/api/settings/sources")
    def get_sources(request: Request) -> SourceSettingsView:
        return _system_settings(request).sources_view()

    @app.put("/api/settings/sources")
    def put_sources(request: Request, body: SourcesBody) -> SourceSettingsView:
        return _system_settings(request).save_sources(body.enabled)

    @app.get("/api/settings/embeddings")
    def get_embeddings(request: Request) -> EmbeddingSettingsView:
        return _system_settings(request).embeddings_view()

    @app.post("/api/settings/embeddings/reembed")
    async def post_reembed(request: Request, body: EmptyBody = _EMPTY) -> ReembedSummary:
        return await run_in_threadpool(_system_settings(request).run_reembed)
