"""Real headless Chromium E2E and <2s cached-paper render gate for the reader."""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import time
from collections.abc import Callable
from contextlib import suppress
from pathlib import Path
from typing import Any

import pytest

from litgleaner.adapters.parsers.pdf_text import PdfTextParser
from litgleaner.application.codec import compress_json
from litgleaner.application.documents import document_key, pdf_key
from litgleaner.infra.cdp_client import (
    BrowserBinary,
    CdpBrowser,
    CdpSession,
    _debug_endpoint,
    detect_local_browser,
)
from litgleaner.infra.cdp_websocket import LoopbackWebSocket
from litgleaner.infra.config import load_config
from litgleaner.ports.store import Artifact, FullTextState
from litgleaner.service import DEFAULT_STATIC_DIR, Service
from tests.e2e.conftest import Harness, paper
from tests.helpers.pdf import Line, make_pdf

_OPEN_BUDGET_SECONDS = 2.0
_ERROR_HOOK = (
    "window.__readerErrors = [];"
    "window.addEventListener('error', (e) => window.__readerErrors.push(String(e.message || e)));"
    "window.addEventListener('unhandledrejection', (e) =>"
    " window.__readerErrors.push(String(e.reason || e)));"
)


def _require_prereqs() -> BrowserBinary:
    required = os.environ.get("LITGLEANER_REQUIRE_BROWSER_PERF") == "1"
    missing = None
    binary = detect_local_browser()
    if not (DEFAULT_STATIC_DIR / "index.html").is_file():
        missing = f"Frontend build missing at {DEFAULT_STATIC_DIR}; run pnpm --dir web build."
    elif binary is None:
        missing = "No local Chrome/Chromium/Edge/Brave binary detected."
    if missing is None and binary is not None:
        return binary
    if required:
        pytest.fail(missing or "Browser performance prerequisites unavailable.")
    pytest.skip(missing or "Browser performance prerequisites unavailable.")
    raise AssertionError("unreachable")


def _seed_cached_paper(harness: Harness) -> str:
    harness.write_papers([paper("Cached Speed Paper", 5)])
    harness.run()
    (paper_id,) = harness.ctx.store.judgments.papers_with_scores()
    lines_p1: list[Line] = [
        "1 Introduction",
        "Cached reader benchmark alpha beta experiments show deterministic layout timing.",
        *[
            f"Paragraph sentence number {i} validates fulltext parser length thresholds."
            for i in range(12)
        ],
    ]
    lines_p2: list[Line] = ["2 Methods", "Secondary page details for multi-page checks."]
    source = make_pdf([lines_p1, lines_p2])
    digest = hashlib.sha256(source).hexdigest()
    document = PdfTextParser().parse(source, digest).document
    key = pdf_key(digest)
    doc_key = document_key(digest, document.parser_id)
    ctx = harness.ctx
    ctx.blobs.put(key, source)
    ctx.blobs.put(doc_key, compress_json(document.to_dict()))
    with ctx.store.atomic():
        ctx.store.papers.add_artifact(
            Artifact(digest, "pdf", key, len(source), "test", "open"), ctx.now_iso()
        )
        ctx.store.papers.save_fulltext(
            FullTextState(str(paper_id), "parsed", digest, doc_key, document.parser_id, "open"),
            ctx.now_iso(),
        )
    return str(paper_id)


def _launch_headless_once(
    binary: BrowserBinary, tmp_path: Path, attempt: int
) -> tuple[CdpBrowser, CdpSession]:
    profile_dir = tmp_path / f"chrome-profile-{attempt}"
    download_dir = tmp_path / f"chrome-downloads-{attempt}"
    stderr_log = tmp_path / f"chrome-stderr-{attempt}.log"
    profile_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    download_dir.mkdir(parents=True, mode=0o700, exist_ok=True)
    extra = (
        ("--no-sandbox", "--no-zygote")
        if sys.platform == "linux" and os.environ.get("GITHUB_ACTIONS") == "true"
        else ()
    )
    args = [
        str(binary.path),
        "--headless=new",
        "--disable-gpu",
        "--disable-dev-shm-usage",
        "--password-store=basic",
        "--use-mock-keychain",
        "--disable-background-networking",
        "--disable-extensions",
        "--disable-sync",
        "--no-first-run",
        "--no-default-browser-check",
        "--window-size=1280,900",
        "--remote-debugging-port=0",
        f"--user-data-dir={profile_dir}",
        *extra,
        "about:blank",
    ]
    with stderr_log.open("wb") as err_stream:
        proc = subprocess.Popen(
            args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err_stream
        )
    browser = CdpBrowser(binary, profile_dir, download_dir)
    browser._process = proc
    try:
        port, endpoint = _debug_endpoint(profile_dir / "DevToolsActivePort", proc, 30.0, None)
        browser._ws = LoopbackWebSocket.connect(port, endpoint)
        target_id = browser.create_target()
        browser.activate_target(target_id)
        session = browser.attach(target_id, capture=False)
        session.call("Runtime.enable")
        session.call(
            "Emulation.setDeviceMetricsOverride",
            {"width": 1280, "height": 900, "deviceScaleFactor": 1, "mobile": False},
        )
        session.call("Page.addScriptToEvaluateOnNewDocument", {"source": _ERROR_HOOK})
        return browser, session
    except Exception as error:
        with suppress(Exception):
            browser.close()
        detail = stderr_log.read_text(encoding="utf-8", errors="replace").strip()[-400:]
        raise AssertionError(f"{error} (stderr: {detail})") from error


def _launch_headless(binary: BrowserBinary, tmp_path: Path) -> tuple[CdpBrowser, CdpSession]:
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            return _launch_headless_once(binary, tmp_path, attempt)
        except Exception as error:
            last_error = error
    assert last_error is not None
    raise last_error


def _wait_until(timeout: float, check: Callable[[], Any], message: str) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.03)
    raise AssertionError(message)


def _open_and_measure_paper(session: CdpSession, paper_id: str) -> float:
    ready_js = (
        "(() => { const p = document.querySelector('.page[data-p=\"0\"]');"
        " const img = p?.querySelector('img.pdf-base');"
        " return Boolean(p && img && img.complete && img.naturalWidth > 0"
        " && p.querySelector('.ov') && p.getBoundingClientRect().height > 100); })()"
    )
    diag_js = (
        "(() => { const p = document.querySelector('.page[data-p=\"0\"]');"
        " const vp = document.querySelector('.pdf-viewport')?.getBoundingClientRect();"
        " const main = document.querySelector('main');"
        " return JSON.stringify({ path: location.pathname,"
        " docCls: main?.className ?? null,"
        " vp: vp ? [vp.width, vp.height] : null,"
        " mainHtml: main?.innerHTML.slice(0, 400) ?? null,"
        " errs: window.__readerErrors }); })()"
    )
    started = time.monotonic()
    session.evaluate(
        f"window.history.pushState({{}}, '', '/papers/{paper_id}');"
        "window.dispatchEvent(new PopStateEvent('popstate')); true"
    )
    try:
        _wait_until(
            5.0,
            lambda: session.evaluate(ready_js),
            "Reader PDF page and overlays did not render",
        )
    except AssertionError as error:
        raise AssertionError(f"{error}: {session.evaluate(diag_js)}") from error
    return time.monotonic() - started


def _exercise_search(session: CdpSession) -> None:
    session.evaluate(
        "document.body.dispatchEvent(new KeyboardEvent('keydown', "
        "{ key: 'f', ctrlKey: true, bubbles: true, cancelable: true })); true"
    )
    _wait_until(
        3.0,
        lambda: session.evaluate(
            "Boolean(document.querySelector('.pdf-findbar input[type=\"search\"]'))"
        ),
        "PDF search bar did not open",
    )
    session.evaluate(
        "(() => { const el = document.querySelector('.pdf-findbar input[type=\"search\"]');"
        " const setter = Object.getOwnPropertyDescriptor("
        "HTMLInputElement.prototype, 'value').set;"
        " setter.call(el, 'benchmark');"
        " el.dispatchEvent(new Event('input', { bubbles: true })); })()"
    )
    _wait_until(
        5.0,
        lambda: session.evaluate(
            "document.querySelector('.pdf-findbar .count')?.textContent?.trim() === '1 / 1'"
        ),
        "PDF search did not find expected single match",
    )
    session.evaluate(
        "document.querySelector('.pdf-findbar input[type=\"search\"]')?.dispatchEvent("
        "new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })); true"
    )
    _wait_until(
        3.0,
        lambda: not session.evaluate("Boolean(document.querySelector('.pdf-findbar'))"),
        "Findbar did not close",
    )


def _exercise_view_toggle(session: CdpSession) -> None:
    session.evaluate(
        "document.body.dispatchEvent("
        "new KeyboardEvent('keydown', { key: '2', bubbles: true })); true"
    )
    _wait_until(
        3.0,
        lambda: session.evaluate(
            "(document.querySelector('.flow')?.textContent ?? '')"
            ".includes('Cached reader benchmark')"
        ),
        "Flow view did not render paper content",
    )
    session.evaluate(
        "document.body.dispatchEvent("
        "new KeyboardEvent('keydown', { key: '1', bubbles: true })); true"
    )
    _wait_until(
        3.0,
        lambda: session.evaluate("Boolean(document.querySelector('.page[data-p=\"0\"]'))"),
        "PDF view did not return",
    )


def test_cached_paper_opens_under_two_seconds_and_supports_search_and_views(
    harness: Harness, tmp_path: Path
) -> None:
    binary = _require_prereqs()
    paper_id = _seed_cached_paper(harness)
    service = Service(
        load_config(harness.root / "config"),
        harness.rebuild(),
        static_dir=DEFAULT_STATIC_DIR,
        port=0,
    )
    service.start()
    browser: CdpBrowser | None = None
    try:
        browser, session = _launch_headless(binary, tmp_path)
        session.navigate(service.launch_url)
        _wait_until(
            10.0,
            lambda: session.evaluate(
                "window.location.pathname === '/' && "
                "Boolean(document.querySelector('h1, main, .screen-in'))"
            ),
            "App shell did not finish launching",
        )
        elapsed = _open_and_measure_paper(session, paper_id)
        assert elapsed < _OPEN_BUDGET_SECONDS, (
            f"cached paper open took {elapsed:.3f}s (>= {_OPEN_BUDGET_SECONDS}s)"
        )
        _exercise_search(session)
        _exercise_view_toggle(session)
        assert session.evaluate("window.__readerErrors") == []
        assert [e for e in browser.events if e.get("method") == "Runtime.exceptionThrown"] == []
    finally:
        if browser is not None:
            browser.close()
        service.stop()
