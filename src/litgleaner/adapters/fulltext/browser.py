"""Reuse an authorized browser session through the local task channel."""

from collections.abc import Mapping
from typing import Any

from litgleaner.domain.errors import WaitingForWork
from litgleaner.ports.browser_bridge import BrowserBridge
from litgleaner.ports.fulltext import FullText, FullTextRequest

_MESSAGES = {
    "captcha": "请在浏览器中手动完成人机验证",
    "sign-in": "请在浏览器中登录出版商或学校账号",
    "site-access": "请在浏览器扩展中授予当前网站访问权限",
    "disconnected": "请打开已安装拾穗扩展的浏览器以重新连接",
    "timeout": "浏览器取文超时，请检查下载页面",
}


class BrowserFullText:
    name = "browser"

    def __init__(
        self, bridge: BrowserBridge | None = None, options: Mapping[str, Any] | None = None
    ) -> None:
        self._bridge = bridge
        self._timeout = float((options or {}).get("timeout_seconds", 120.0))

    def fetch(self, request: FullTextRequest) -> FullText | None:
        doi = next((alias.value for alias in request.aliases if alias.scheme == "doi"), None)
        if self._bridge is None or doi is None:
            return None
        result = self._bridge.fetch_pdf(
            request.paper_id, doi, request.title, timeout_seconds=self._timeout
        )
        if result.status == "attention":
            raise WaitingForWork(
                _MESSAGES.get(result.reason or "", "请在浏览器中检查论文下载页面"),
                retry_after_seconds=30,
                source=self.name,
            )
        if result.status == "ok" and result.content:
            return FullText(result.content, "subscribed", self.name)
        return None
