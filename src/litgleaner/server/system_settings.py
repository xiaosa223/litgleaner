import sys
from typing import cast

from fastapi import FastAPI, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import Field

from litgleaner.domain.errors import InvalidRequest
from litgleaner.ports.source_settings import (
    AutostartSettingsView,
    EmbeddingSettingsView,
    LanguageSettingsView,
    ReembedSummary,
    SourceSettingsView,
    SystemSettings,
)
from litgleaner.server.app_settings import install_app_settings_routes
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import RequestBody


class SourcesBody(RequestBody):
    enabled: dict[str, bool] = Field(min_length=1, max_length=64)


class EmptyBody(RequestBody):
    pass


class LanguageBody(RequestBody):
    ui: object = None
    reading: object = None


class AutostartBody(RequestBody):
    enabled: bool = Field(strict=True)


_EMPTY = EmptyBody()


def _optional_settings(request: Request) -> SystemSettings | None:
    return cast(SystemSettings | None, getattr(request.app.state, "system_settings", None))


def _system_settings(request: Request) -> SystemSettings:
    settings = _optional_settings(request)
    if settings is None:
        raise InvalidRequest("当前运行方式暂不支持在界面里修改系统设置")
    return settings


def install_system_settings_routes(app: FastAPI) -> None:
    install_app_settings_routes(app)

    @app.get("/api/settings/language")
    def get_language(request: Request, ctx: Context) -> LanguageSettingsView:
        settings = _optional_settings(request)
        if settings is None:
            return LanguageSettingsView(ctx.settings.ui_language, ctx.settings.reading_language)
        return settings.language_view()

    @app.put("/api/settings/language")
    def put_language(request: Request, body: LanguageBody) -> LanguageSettingsView:
        if not isinstance(body.ui, str):
            raise InvalidRequest("language_ui_invalid")
        if not isinstance(body.reading, str):
            raise InvalidRequest("language_reading_invalid")
        return _system_settings(request).save_language(body.ui, body.reading)

    @app.get("/api/settings/sources")
    def get_sources(request: Request) -> SourceSettingsView:
        return _system_settings(request).sources_view()

    @app.put("/api/settings/sources")
    def put_sources(request: Request, body: SourcesBody) -> SourceSettingsView:
        return _system_settings(request).save_sources(body.enabled)

    @app.get("/api/settings/autostart")
    def get_autostart(request: Request) -> AutostartSettingsView:
        settings = _optional_settings(request)
        if settings is None:
            return AutostartSettingsView(False, False, sys.platform, "unavailable")
        return settings.autostart_view()

    @app.put("/api/settings/autostart")
    def put_autostart(request: Request, body: AutostartBody) -> AutostartSettingsView:
        return _system_settings(request).save_autostart(body.enabled)

    @app.get("/api/settings/embeddings")
    def get_embeddings(request: Request) -> EmbeddingSettingsView:
        return _system_settings(request).embeddings_view()

    @app.post("/api/settings/embeddings/reembed")
    async def post_reembed(request: Request, body: EmptyBody = _EMPTY) -> ReembedSummary:
        return await run_in_threadpool(_system_settings(request).run_reembed)
