"""Serial publisher navigation with a human-attention checkpoint."""

import time
from collections.abc import Callable

from litgleaner.domain.identity import normalize_doi
from litgleaner.infra import academic_browser_dom as dom
from litgleaner.infra.cdp_client import CdpCommandError, CdpSession
from litgleaner.infra.publisher_profiles import PublisherProfile, publisher_profile
from litgleaner.infra.publisher_router import build_pdf_candidates, verify_downloaded_pdf


class ArticleWorkflow:
    def __init__(
        self,
        session: CdpSession,
        doi: str,
        title: str,
        *,
        aliases: tuple[str, ...],
        rewrite: Callable[[str], str],
        deadline: float,
        stopped: Callable[[], bool],
    ) -> None:
        self.session = session
        self.doi = normalize_doi(doi) or doi
        self.title = title
        self.aliases = aliases
        self.rewrite = rewrite
        self.deadline = deadline
        self.stopped = stopped
        self.profile: PublisherProfile = publisher_profile(self.doi)

    def checkpoint(self) -> tuple[str, str]:
        if self.stopped() or time.monotonic() >= self.deadline:
            raise TimeoutError("Academic browser task ended")
        try:
            url, ready, reason = dom.page_state(self.session)
        except CdpCommandError:
            return "", ""
        if reason is not None:
            raise dom.BrowserAttention(reason)
        return url, ready

    def _check(self) -> None:
        self.checkpoint()

    def _capture(self, seconds: float) -> bytes | None:
        deadline = min(self.deadline, time.monotonic() + seconds)
        while time.monotonic() < deadline:
            for content in self.session.wait_for_download(deadline - time.monotonic(), self._check):
                self._check()
                if verify_downloaded_pdf(content, self.doi, self.title):
                    return content
        return None

    def _settle(self, previous: str, timeout: float = 4.0) -> str:
        end = min(self.deadline, time.monotonic() + timeout)
        while True:
            url, ready = self.checkpoint()
            if url and url != previous and ready == "complete":
                return url
            if time.monotonic() >= end:
                return url
            self.session.browser.poll(0.15)

    def _quick_same_origin_pdf(self, urls: tuple[str, ...]) -> bytes | None:
        for url in urls[:4]:
            target = self.rewrite(url)
            if dom.fetch_pdf_in_page(self.session, target) and (content := self._capture(0.5)):
                return content
        return None

    def _institutional_entry(self, url: str) -> str:
        if not dom.looks_logged_out(self.session, self.profile, self.aliases):
            return url
        if not dom.click_sso_entry(self.session, self.profile, self.aliases):
            return url
        current = self._settle(url, 2.0)
        if not self.aliases:
            if dom.has_institution_picker(self.session, self.profile):
                raise dom.BrowserAttention("sign-in")
            return current
        for _ in range(8):
            self._check()
            if dom.select_institution(self.session, self.profile, self.aliases):
                current = self._settle(current, 1.5)
            elif not dom.has_institution_picker(self.session, self.profile):
                break
            self.session.browser.poll(0.2)
            self._check()
        return current

    def _download_candidate(self, target: str) -> bytes | None:
        if dom.fetch_pdf_in_page(self.session, target) and (content := self._capture(0.5)):
            return content
        current, _ = self.checkpoint()
        if target != current:
            self.session.navigate(target)
        return self._capture(4.0)

    def _try_candidates(self, source_url: str, candidates: tuple[str, ...]) -> bytes | None:
        attempted: set[str] = set()
        queue = list(candidates)
        while queue and len(attempted) < 8:
            target = self.rewrite(queue.pop(0))
            if target in attempted:
                continue
            attempted.add(target)
            if content := self._download_candidate(target):
                return content
            self._check()
            followups = build_pdf_candidates(
                self.profile,
                self.doi,
                source_url=source_url,
                discovered_urls=dom.discover_pdf_urls(self.session, self.profile),
            )
            queue.extend(
                url for url in followups if self.rewrite(url) not in attempted and url not in queue
            )
        return None

    def run(self, *, resumed: bool) -> bytes | None:
        initial, _ = self.checkpoint()
        if resumed and (content := self._capture(0.25)) is not None:
            return content
        self.session.navigate(self.rewrite(self.profile.article_url(self.doi)))
        source_url = self._settle(initial)
        if content := self._capture(0.25):
            return content
        self._check()
        dom.dismiss_cookie_banners(self.session)
        initial_urls = dom.discover_pdf_urls(self.session, self.profile)
        if content := self._quick_same_origin_pdf(initial_urls):
            return content
        source_url = self._institutional_entry(source_url)
        discovered = dom.discover_pdf_urls(self.session, self.profile)
        candidates = build_pdf_candidates(
            self.profile,
            self.doi,
            source_url=source_url,
            discovered_urls=discovered,
        )
        if (
            not discovered
            and dom.click_pdf_entry(self.session, self.profile, self.doi)
            and (content := self._capture(4.0))
        ):
            return content
        if content := self._try_candidates(source_url, candidates):
            return content
        self._check()
        if dom.has_access_gate(self.session, self.profile):
            raise dom.BrowserAttention("sign-in")
        return None
