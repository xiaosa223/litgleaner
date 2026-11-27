"""Real-Chrome end-to-end verification of LitGleaner's built-in academic browser."""

from __future__ import annotations

import logging
import tempfile
import threading
import time
from dataclasses import dataclass
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from tests.helpers.pdf import make_pdf

from litgleaner.infra import academic_browser_settings, academic_browser_workflow
from litgleaner.infra.academic_browser import LocalAcademicBrowser
from litgleaner.infra.cdp_client import detect_local_browser
from litgleaner.infra.publisher_profiles import PublisherProfile
from litgleaner.ports.browser_bridge import BrowserTaskOutcome

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class MockArticles:
    oa_doi: str = "10.1234/oa-fast-path"
    oa_title: str = "Open Access Fast Path Study"
    att_doi: str = "10.1234/attachment-pdf"
    att_title: str = "Attachment Download Verification Paper"
    sub_doi: str = "10.1234/subscribed-sso"
    sub_title: str = "Institutional Subscription SSO Paper"
    captcha_doi: str = "10.1234/captcha-gate"
    captcha_title: str = "Anti Bot Challenge Paper"


class MockPublisherServer:
    def __init__(self) -> None:
        self.articles = MockArticles()
        self.pdfs = {
            "oa": make_pdf([[self.articles.oa_title, self.articles.oa_doi]]),
            "att": make_pdf([[self.articles.att_title, self.articles.att_doi]]),
            "sub": make_pdf([[self.articles.sub_title, self.articles.sub_doi]]),
        }
        self.captcha_clicks = 0
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)

    @property
    def base_url(self) -> str:
        host, port = self.server.server_address
        return f"http://{host!s}:{port}"

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def _cookies(self) -> dict[str, str]:
                cookie = SimpleCookie()
                cookie.load(self.headers.get("Cookie", ""))
                return {name: morsel.value for name, morsel in cookie.items()}

            def _send_html(
                self, body: str, status: int = 200, cookies: tuple[str, ...] = ()
            ) -> None:
                payload = body.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                for header in cookies:
                    self.send_header("Set-Cookie", header)
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def _send_pdf(self, data: bytes, *, attachment: bool) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "application/pdf")
                if attachment:
                    self.send_header("Content-Disposition", 'attachment; filename="article.pdf"')
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _redirect(self, location: str, cookies: tuple[str, ...] = ()) -> None:
                self.send_response(302)
                self.send_header("Location", location)
                for header in cookies:
                    self.send_header("Set-Cookie", header)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def _dispatch(
                self, path: str, cookies: dict[str, str]
            ) -> tuple[str, int, str, tuple[str, ...]]:
                if path.startswith("/doi/"):
                    routes = {
                        outer.articles.oa_doi: "/article/oa",
                        outer.articles.att_doi: "/article/att",
                        outer.articles.sub_doi: "/article/sub",
                        outer.articles.captcha_doi: "/article/captcha",
                    }
                    return ("redirect", 302, routes.get(path.removeprefix("/doi/"), "/404"), ())
                if path == "/article/sub" and cookies.get("pub_sub") != "ok":
                    return (
                        "html",
                        200,
                        f"<!doctype html><title>{outer.articles.sub_title}</title>"
                        f"<h1>{outer.articles.sub_title}</h1>"
                        '<button type="button">Buy Article $39</button>'
                        '<a href="/wayf">Access through your institution</a>',
                        (),
                    )
                if path == "/idp/login":
                    if cookies.get("idp_auth") == "valid":
                        return ("redirect", 302, "/article/sub", ("pub_sub=ok; Path=/; HttpOnly",))
                    return (
                        "html",
                        200,
                        "<!doctype html><title>University SSO Sign In</title>"
                        "<h1>Unified Identity Authentication</h1>"
                        '<form action="/idp/complete" method="get">'
                        '<input type="text" name="username"><input type="password" name="password">'
                        '<button type="submit">Sign In</button></form>',
                        (),
                    )
                pages: dict[str, tuple[str, int, str, tuple[str, ...]]] = {
                    "/article/oa": (
                        "html",
                        200,
                        f"<!doctype html><title>{outer.articles.oa_title}</title>"
                        f'<meta name="citation_pdf_url" content="{outer.base_url}/pdf/oa.pdf">'
                        '<header><a href="/wayf">Access through your institution</a></header>'
                        f"<h1>{outer.articles.oa_title}</h1><a href='/pdf/oa.pdf'>Download PDF</a>",
                        (),
                    ),
                    "/article/att": (
                        "html",
                        200,
                        f"<!doctype html><title>{outer.articles.att_title}</title>"
                        f"<h1>{outer.articles.att_title}</h1>"
                        '<a href="/download/att.pdf">Full Text PDF</a>',
                        (),
                    ),
                    "/article/sub": (
                        "html",
                        200,
                        f"<!doctype html><title>{outer.articles.sub_title}</title>"
                        f'<meta name="citation_pdf_url" content="{outer.base_url}/pdf/sub.pdf">'
                        f"<h1>{outer.articles.sub_title}</h1>",
                        (),
                    ),
                    "/wayf": (
                        "html",
                        200,
                        "<!doctype html><title>Select Institution</title>"
                        "<h1>Find your institution</h1>"
                        '<input type="search" placeholder="Search your institution">'
                        '<a href="/idp/login">Example University</a>',
                        (),
                    ),
                    "/idp/seed": (
                        "html",
                        200,
                        "<!doctype html><title>IdP Ready</title><p>Session Active</p>",
                        ("idp_auth=valid; Path=/; HttpOnly",),
                    ),
                    "/idp/clear": (
                        "html",
                        200,
                        "<!doctype html><title>Cleared</title>",
                        (
                            "idp_auth=deleted; Path=/; Max-Age=0",
                            "pub_sub=deleted; Path=/; Max-Age=0",
                        ),
                    ),
                    "/idp/complete": (
                        "redirect",
                        302,
                        "/article/sub",
                        ("idp_auth=valid; Path=/; HttpOnly", "pub_sub=ok; Path=/; HttpOnly"),
                    ),
                    "/article/captcha": (
                        "html",
                        200,
                        "<!doctype html><title>Just a moment...</title>"
                        '<h1>Verify you are human</h1><div class="cf-turnstile"></div>'
                        "<button onclick=\"fetch('/captcha-clicked')\">Verify</button>",
                        (),
                    ),
                }
                return pages.get(path, ("html", 404, "Not Found", ()))

            def do_GET(self) -> None:
                path = self.path.split("?", 1)[0]
                cookies = self._cookies()
                if path == "/captcha-clicked":
                    outer.captcha_clicks += 1
                    self._send_html("clicked")
                    return
                if path == "/pdf/oa.pdf":
                    self._send_pdf(outer.pdfs["oa"], attachment=False)
                    return
                if path == "/download/att.pdf":
                    self._send_pdf(outer.pdfs["att"], attachment=True)
                    return
                if path == "/pdf/sub.pdf":
                    if cookies.get("pub_sub") == "ok":
                        self._send_pdf(outer.pdfs["sub"], attachment=False)
                    else:
                        self._send_html("Forbidden", status=403)
                    return
                kind, status, body, set_cookies = self._dispatch(path, cookies)
                if kind == "redirect":
                    self._redirect(body, set_cookies)
                else:
                    self._send_html(body, status=status, cookies=set_cookies)

        return Handler

    def start(self) -> None:
        self.thread.start()

    def stop(self) -> None:
        self.server.shutdown()
        self.server.server_close()


class _LocalDoiProfile(PublisherProfile):
    def __init__(self, base_url: str) -> None:
        super().__init__(name="local-e2e")
        self._base_url = base_url

    def article_url(self, doi: str) -> str:
        return f"{self._base_url}/doi/{doi}"


def _install_local_doi_routing(base_url: str) -> None:
    profile = _LocalDoiProfile(base_url)
    academic_browser_workflow.publisher_profile = lambda _doi: profile
    orig_rewrite = academic_browser_settings.rewrite_campus_url

    def _rewrite(
        url: str,
        *,
        webvpn_host: str | None = None,
        key: bytes = academic_browser_settings.DEFAULT_KEY,
        iv: bytes = academic_browser_settings.DEFAULT_IV,
        ezproxy_prefix: str | None = None,
    ) -> str:
        if url.startswith(base_url):
            return url
        return orig_rewrite(
            url,
            webvpn_host=webvpn_host,
            key=key,
            iv=iv,
            ezproxy_prefix=ezproxy_prefix,
        )

    academic_browser_settings.rewrite_campus_url = _rewrite


def _complete_login_on_attention_tab(manager: LocalAcademicBrowser) -> None:
    tab = manager._attention_tab
    assert tab is not None, "Expected open attention tab during sign-in pause"
    tab.session.evaluate(
        "(() => {"
        " const f = document.querySelector('form');"
        " if (f) { f.submit(); return true; }"
        " return false;"
        "})()"
    )
    time.sleep(0.5)


def _clear_browser_cookies(manager: LocalAcademicBrowser, base_url: str) -> None:
    assert manager._browser is not None
    tid = manager._browser.create_target()
    try:
        sess = manager._browser.attach(tid, capture=False)
        sess.navigate(f"{base_url}/idp/clear")
        time.sleep(0.3)
    finally:
        manager._browser.close_target(tid)


def main() -> None:
    binary = detect_local_browser()
    assert binary is not None, "Expected a desktop Chrome/Edge binary installed on macOS"
    server = MockPublisherServer()
    server.start()
    _install_local_doi_routing(server.base_url)
    try:
        with tempfile.TemporaryDirectory(prefix="litgleaner-ab-e2e-") as tmp:
            manager = LocalAcademicBrowser(Path(tmp), min_interval_seconds=0)
            try:
                arts = server.articles
                # 1. OA fast path (even with institutional login link in header & zero config)
                res_oa = manager.fetch_pdf("oa-1", arts.oa_doi, arts.oa_title, timeout_seconds=30)
                assert res_oa == BrowserTaskOutcome("ok", server.pdfs["oa"]), res_oa

                # 2. Attachment PDF download (Content-Disposition: attachment)
                res_att = manager.fetch_pdf(
                    "att-1", arts.att_doi, arts.att_title, timeout_seconds=30
                )
                assert res_att == BrowserTaskOutcome("ok", server.pdfs["att"]), res_att

                # 3. Persistent IdP cookie hands-free SSO capture
                manager.configure(institution="Example University", auto_launch=True)
                assert manager._browser is not None
                seed_tab = manager._browser.create_target()
                try:
                    manager._browser.attach(seed_tab, capture=False).navigate(
                        f"{server.base_url}/idp/seed"
                    )
                    time.sleep(0.3)
                finally:
                    manager._browser.close_target(seed_tab)

                res_sso = manager.fetch_pdf(
                    "sub-1", arts.sub_doi, arts.sub_title, timeout_seconds=30
                )
                assert res_sso == BrowserTaskOutcome("ok", server.pdfs["sub"]), res_sso

                # 4. Human sign-in pause -> resume after login
                _clear_browser_cookies(manager, server.base_url)
                res_pause = manager.fetch_pdf(
                    "sub-2", arts.sub_doi, arts.sub_title, timeout_seconds=30
                )
                assert res_pause == BrowserTaskOutcome("attention", reason="sign-in"), res_pause
                _complete_login_on_attention_tab(manager)
                res_resume = manager.fetch_pdf(
                    "sub-2", arts.sub_doi, arts.sub_title, timeout_seconds=30
                )
                assert res_resume == BrowserTaskOutcome("ok", server.pdfs["sub"]), res_resume

                # 5. CAPTCHA / anti-bot immediate stop with zero clicks
                _clear_browser_cookies(manager, server.base_url)
                started = time.monotonic()
                res_cap = manager.fetch_pdf(
                    "cap-1", arts.captcha_doi, arts.captcha_title, timeout_seconds=30
                )
                elapsed = time.monotonic() - started
                assert res_cap == BrowserTaskOutcome("attention", reason="captcha"), res_cap
                assert elapsed < 6.0, f"Expected immediate stop on CAPTCHA, took {elapsed:.2f}s"
                assert server.captcha_clicks == 0
                logger.info(
                    "Real %s E2E passed (OA, attachment, SSO, pause/resume, CAPTCHA %.2fs)",
                    binary.name,
                    elapsed,
                )
            finally:
                manager.close()
    finally:
        server.stop()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
