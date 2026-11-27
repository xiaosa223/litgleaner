"""Dedicated, persistent browser with a single academic download channel."""

import logging
import os
import threading
import time
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.identity import normalize_doi
from litgleaner.infra.academic_browser_dom import BrowserAttention
from litgleaner.infra.academic_browser_settings import (
    AcademicBrowserSettings,
    CampusRewriter,
    load_settings,
    save_settings,
)
from litgleaner.infra.academic_browser_workflow import ArticleWorkflow
from litgleaner.infra.campus_gateway import search_schools
from litgleaner.infra.cdp_client import (
    BrowserBinary,
    CdpBrowser,
    CdpCommandError,
    CdpSession,
    detect_local_browser,
)
from litgleaner.infra.publisher_profiles import institution_aliases
from litgleaner.ports.browser_bridge import (
    AcademicBrowserStatus,
    AcademicPortal,
    AcademicSchoolEntry,
    AcademicSetting,
    BrowserTaskOutcome,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class _ArticleTab:
    paper_id: str
    target_id: str
    session: CdpSession


class LocalAcademicBrowser:
    def __init__(self, data_dir: Path, *, min_interval_seconds: float = 4.0) -> None:
        self._settings_path = data_dir / "academic-browser.json"
        self._profile = data_dir / "academic-browser-profile"
        self._download_dir = data_dir / "academic-browser-downloads"
        self._settings = load_settings(self._settings_path)
        self._channel = threading.Lock()
        self._state = threading.RLock()
        self._stop = threading.Event()
        self._browser: CdpBrowser | None = None
        self._portal_target: tuple[str, str] | None = None
        self._active_paper_id: str | None = None
        self._attention_target_id: str | None = None
        self._attention_reason: str | None = None
        self._attention_tab: _ArticleTab | None = None
        self._last_finished = float("-inf")
        self._interval = max(0, min_interval_seconds)

    def _binary(self) -> BrowserBinary | None:
        if self._stop.is_set() or os.environ.get("LITGLEANER_DISABLE_ACADEMIC_BROWSER") == "1":
            return None
        return detect_local_browser()

    def status(self) -> AcademicBrowserStatus:
        binary = self._binary()
        with self._state:
            settings = self._settings
            running = bool(self._browser and self._browser.running)
            return AcademicBrowserStatus(
                binary is not None,
                binary.name if binary else None,
                running,
                str(self._profile),
                settings.institution,
                settings.school,
                settings.webvpn_host or settings.school_gateway,
                settings.ezproxy_prefix,
                settings.carsi_enabled,
                settings.auto_launch,
                self._active_paper_id,
                self._attention_reason,
            )

    def configure(
        self,
        *,
        institution: str | AcademicSetting | None = AcademicSetting.UNCHANGED,
        school: str | AcademicSetting | None = AcademicSetting.UNCHANGED,
        webvpn_host: str | AcademicSetting | None = AcademicSetting.UNCHANGED,
        ezproxy_prefix: str | AcademicSetting | None = AcademicSetting.UNCHANGED,
        carsi_enabled: bool | None = None,
        auto_launch: bool | None = None,
    ) -> AcademicBrowserStatus:
        with self._state:
            values = self._settings.model_dump()
            for key, value in {
                "institution": institution,
                "school": school,
                "webvpn_host": webvpn_host,
                "ezproxy_prefix": ezproxy_prefix,
            }.items():
                if value is not AcademicSetting.UNCHANGED:
                    values[key] = value
            for key, flag in {"carsi_enabled": carsi_enabled, "auto_launch": auto_launch}.items():
                if flag is not None:
                    values[key] = flag
            try:
                settings = AcademicBrowserSettings.model_validate(values)
            except ValidationError:
                raise InvalidRequest("学校代理须为无凭据的公网 HTTPS 地址") from None
            save_settings(self._settings_path, settings)
            self._settings = settings
            return self.status()

    def search_schools(self, query: str, *, limit: int = 20) -> tuple[AcademicSchoolEntry, ...]:
        return tuple(
            AcademicSchoolEntry(item.name, item.province, item.host, item.school_type)
            for item in search_schools(query, limit)
        )

    def _get_browser(self, binary: BrowserBinary) -> CdpBrowser:
        browser = self._browser
        if browser is not None and browser.running:
            return browser
        if browser is not None:
            browser.close()
        with self._state:
            self._clear_attention()
            self._portal_target = None
            browser = CdpBrowser(binary, self._profile, self._download_dir)
            self._browser = browser
        browser.launch()
        return browser

    def _clear_attention(self) -> None:
        self._attention_tab = None
        self._attention_target_id = None
        self._attention_reason = None

    def open_portal(self, target: AcademicPortal = "portal") -> bool:
        if not self._channel.acquire(blocking=False):
            return False
        try:
            if target == "focus":
                return self._binary() is not None and self._focus()
            if (binary := self._binary()) is None or (
                url := self._settings.portal_url(target)
            ) is None:
                return False
            browser = self._get_browser(binary)
            if self._portal_target and self._portal_target[0] == url:
                with suppress(CdpCommandError):
                    browser.activate_target(self._portal_target[1])
                    return True
            target_id = browser.create_target()
            try:
                browser.activate_target(target_id)
                browser.attach(target_id, capture=False).navigate(url)
            except OSError:
                with suppress(OSError):
                    browser.close_target(target_id)
                raise
            self._portal_target = (url, target_id)
            return True
        except (OSError, ValueError) as error:
            logger.debug("学术浏览器入口不可用：%s", type(error).__name__)
            return False
        finally:
            self._channel.release()

    def _focus(self) -> bool:
        browser = self._browser
        target = self._attention_target_id or (
            self._portal_target[1] if self._portal_target else None
        )
        if browser and browser.running and target:
            try:
                browser.activate_target(target)
            except OSError:
                with self._state:
                    self._clear_attention()
                return False
            return True
        return False

    def fetch_pdf(
        self, paper_id: str, doi: str, title: str, *, timeout_seconds: float = 120.0
    ) -> BrowserTaskOutcome:
        normalized = normalize_doi(doi)
        if normalized is None or timeout_seconds <= 0 or self._binary() is None:
            return BrowserTaskOutcome("not_found")
        deadline = time.monotonic() + timeout_seconds
        while not self._stop.is_set():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            if self._channel.acquire(timeout=min(remaining, 0.2)):
                try:
                    return self._fetch_serial(paper_id, normalized, title, deadline)
                finally:
                    self._channel.release()
        return BrowserTaskOutcome("not_found")

    def _fetch_serial(
        self, paper_id: str, doi: str, title: str, deadline: float
    ) -> BrowserTaskOutcome:
        binary = self._binary()
        settings = self._settings
        if binary is None or (
            not settings.auto_launch and not (self._browser and self._browser.running)
        ):
            return BrowserTaskOutcome("not_found")
        delay = max(0, self._last_finished + self._interval - time.monotonic())
        if delay >= deadline - time.monotonic() or self._stop.wait(delay):
            return BrowserTaskOutcome("not_found")
        try:
            rewrite = settings.validated_rewriter()
            browser = self._get_browser(binary)
            aliases = institution_aliases(settings.institution, settings.school)
            return self._run_article(
                browser, paper_id, doi, title, aliases=aliases, rewrite=rewrite, deadline=deadline
            )
        except (OSError, ValueError) as error:
            logger.debug("学术浏览器取文未完成：%s", type(error).__name__)
            return BrowserTaskOutcome("not_found")
        finally:
            with self._state:
                self._active_paper_id = None
            self._last_finished = time.monotonic()

    def _run_article(
        self,
        browser: CdpBrowser,
        paper_id: str,
        doi: str,
        title: str,
        *,
        aliases: tuple[str, ...],
        rewrite: CampusRewriter,
        deadline: float,
    ) -> BrowserTaskOutcome:
        tab = self._attention_tab
        if tab and tab.paper_id != paper_id:
            return BrowserTaskOutcome("attention", reason=self._attention_reason)
        resumed = tab is not None
        target = tab.target_id if tab else browser.create_target()
        preserve = False
        with self._state:
            self._active_paper_id = paper_id
        try:
            session = tab.session if tab else browser.attach(target)
            workflow = ArticleWorkflow(
                session,
                doi,
                title,
                aliases=aliases,
                rewrite=rewrite,
                deadline=deadline,
                stopped=self._stop.is_set,
            )
            if data := workflow.run(resumed=resumed):
                return BrowserTaskOutcome("ok", data)
            return BrowserTaskOutcome("not_found")
        except BrowserAttention as attention:
            preserve = True
            with self._state:
                changed = self._attention_reason != attention.reason
                self._attention_tab = _ArticleTab(paper_id, target, session)
                self._attention_target_id = target
                self._attention_reason = attention.reason
            if changed:
                with suppress(OSError):
                    browser.activate_target(target)
            return BrowserTaskOutcome("attention", reason=attention.reason)
        finally:
            if not preserve:
                with self._state:
                    self._clear_attention()
                with suppress(OSError):
                    browser.close_target(target)

    def close(self) -> None:
        self._stop.set()
        with self._channel, self._state:
            if self._browser:
                self._browser.close()
                self._browser = None
            self._portal_target = None
            self._clear_attention()
