"""Get a subscribed article through the dedicated browser port."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from litgleaner.domain.errors import WaitingForWork
from litgleaner.ports.browser_bridge import AcademicBrowser
from litgleaner.ports.fulltext import FullText, FullTextRequest


class AcademicBrowserFullText:
    name = "academic_browser"

    def __init__(
        self,
        browser: AcademicBrowser | None,
        options: Mapping[str, Any],
        *,
        automatic: bool = False,
    ) -> None:
        self._browser = browser
        self._options = options
        self._timeout = float(options.get("timeout_seconds", 120.0))
        self._automatic = automatic

    def on_demand(self) -> AcademicBrowserFullText:
        return AcademicBrowserFullText(self._browser, self._options)

    def fetch(self, request: FullTextRequest) -> FullText | None:
        doi = next((alias.value for alias in request.aliases if alias.scheme == "doi"), None)
        if self._browser is None or doi is None:
            return None
        if self._automatic:
            status = self._browser.status()
            if not status.available or not (
                status.running
                or status.institution
                or status.school
                or status.webvpn_host
                or status.ezproxy_prefix
                or status.carsi_enabled
            ):
                return None
        result = self._browser.fetch_pdf(
            request.paper_id,
            doi,
            request.title,
            timeout_seconds=self._timeout,
        )
        if result.status == "attention":
            message = (
                "请在学术浏览器中手动完成人机验证"
                if result.reason == "captcha"
                else "请在学术浏览器中手动登录机构账号"
            )
            raise WaitingForWork(message, retry_after_seconds=30, source=self.name)
        if result.status == "ok" and result.content:
            return FullText(result.content, "subscribed", self.name)
        return None
