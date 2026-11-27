"""Session-authenticated academic browser controls."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict

from litgleaner.ports.browser_bridge import (
    AcademicBrowser,
    AcademicBrowserStatus,
    AcademicPortal,
    AcademicSchoolEntry,
    AcademicSetting,
)
from litgleaner.server.runtime import Context


class _Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    institution: str | None = None
    school: str | None = None
    webvpn_host: str | None = None
    ezproxy_prefix: str | None = None
    carsi_enabled: bool | None = None
    auto_launch: bool | None = None

    def update(self, field: str, value: str | None) -> str | AcademicSetting | None:
        return value if field in self.model_fields_set else AcademicSetting.UNCHANGED


class _Open(BaseModel):
    target: AcademicPortal = "portal"


def _browser(ctx: Context) -> AcademicBrowser:
    if ctx.academic_browser is None:
        raise HTTPException(404, "学术浏览器未启用")
    return ctx.academic_browser


Browser = Annotated[AcademicBrowser, Depends(_browser)]
router = APIRouter(prefix="/api/academic-browser")


@router.get("/status")
def status(browser: Browser) -> AcademicBrowserStatus:
    return browser.status()


@router.get("/schools")
def schools(
    browser: Browser,
    q: Annotated[str, Query(max_length=200)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
) -> tuple[AcademicSchoolEntry, ...]:
    return browser.search_schools(q, limit=limit)


@router.put("/settings")
def settings(browser: Browser, body: _Settings) -> AcademicBrowserStatus:
    return browser.configure(
        institution=body.update("institution", body.institution),
        school=body.update("school", body.school),
        webvpn_host=body.update("webvpn_host", body.webvpn_host),
        ezproxy_prefix=body.update("ezproxy_prefix", body.ezproxy_prefix),
        carsi_enabled=body.carsi_enabled,
        auto_launch=body.auto_launch,
    )


@router.post("/open")
def open_portal(browser: Browser, body: _Open) -> dict[str, bool]:
    return {"ok": browser.open_portal(body.target)}
