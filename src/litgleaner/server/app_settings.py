from typing import cast

from fastapi import FastAPI, Request
from pydantic import Field

from litgleaner.domain.errors import InvalidRequest
from litgleaner.ports.app_settings import AppPreferences, DataDirView, VersionSettingsView
from litgleaner.server.schemas import RequestBody


class VersionBody(RequestBody):
    check_enabled: bool = Field(strict=True)


class DataDirBody(RequestBody):
    path: str = Field(strict=True, min_length=1)
    copy_existing: bool = Field(strict=True)


def _settings(request: Request) -> AppPreferences:
    preferences = cast(AppPreferences | None, getattr(request.app.state, "app_preferences", None))
    if preferences is None:
        raise InvalidRequest("当前运行方式暂不支持修改应用设置")
    return preferences


def install_app_settings_routes(app: FastAPI) -> None:
    @app.get("/api/settings/version")
    def get_version(request: Request, refresh: bool = False) -> VersionSettingsView:
        return _settings(request).version_view(refresh=refresh)

    @app.put("/api/settings/version")
    def put_version(request: Request, body: VersionBody) -> VersionSettingsView:
        return _settings(request).save_version(body.check_enabled)

    @app.get("/api/settings/data-dir")
    def get_data_dir(request: Request) -> DataDirView:
        return _settings(request).data_dir_view()

    @app.put("/api/settings/data-dir")
    def put_data_dir(request: Request, body: DataDirBody) -> DataDirView:
        return _settings(request).save_data_dir(body.path, copy_existing=body.copy_existing)
