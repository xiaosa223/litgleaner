from fastapi import FastAPI
from pydantic import Field

from litgleaner.domain.errors import InvalidRequest
from litgleaner.ports.extensions import LibrarySettingsView, LocalSettings
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import RequestBody


class LibrarySettingBody(RequestBody):
    enabled: bool
    collection: str | None = Field(default=None, min_length=1, max_length=200)


def _settings(ctx: Context) -> LocalSettings:
    if ctx.local_settings is None:
        raise InvalidRequest("当前运行环境不支持保存文献库设置")
    return ctx.local_settings


def install_zotero_routes(app: FastAPI) -> None:
    @app.get("/api/settings/zotero")
    def settings(ctx: Context) -> LibrarySettingsView:
        if ctx.local_settings is None:
            return LibrarySettingsView(False, False, False, False, "", True)
        return ctx.local_settings.library_view()

    @app.put("/api/settings/zotero")
    def save(ctx: Context, body: LibrarySettingBody) -> LibrarySettingsView:
        return _settings(ctx).save_library(body.enabled, body.collection)

    @app.post("/api/settings/zotero/authorize")
    def authorize(ctx: Context) -> LibrarySettingsView:
        return _settings(ctx).authorize_library()
