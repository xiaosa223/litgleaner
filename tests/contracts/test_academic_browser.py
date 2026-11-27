from importlib import import_module
from unittest.mock import Mock

import pytest
from tests.helpers.pdf import make_pdf

from litgleaner.adapters.fulltext.academic_browser import AcademicBrowserFullText
from litgleaner.domain.errors import WaitingForWork
from litgleaner.domain.identity import Alias
from litgleaner.infra.academic_browser import LocalAcademicBrowser
from litgleaner.infra.cdp_client import BrowserBinary
from litgleaner.ports.browser_bridge import BrowserTaskOutcome
from litgleaner.ports.fulltext import FullText, FullTextRequest

BROWSER = import_module("litgleaner.infra.academic_browser")
DOI = "10.1234/academic"
TITLE = "Verified Academic Browser Article"
REQUEST = FullTextRequest("paper", TITLE, (Alias("doi", DOI),))
PDF = make_pdf([[TITLE, DOI]])


def test_fulltext_uses_doi_and_maps_browser_outcomes():
    browser = Mock()
    adapter = AcademicBrowserFullText(browser, {"timeout_seconds": 12})
    browser.fetch_pdf.return_value = BrowserTaskOutcome("ok", PDF)
    assert adapter.fetch(REQUEST) == FullText(PDF, "subscribed", "academic_browser")
    browser.fetch_pdf.assert_called_once_with("paper", DOI, TITLE, timeout_seconds=12)
    browser.fetch_pdf.return_value = BrowserTaskOutcome("attention", reason="captcha")
    with pytest.raises(WaitingForWork, match="人机验证") as error:
        adapter.fetch(REQUEST)
    assert error.value.source == "academic_browser"
    browser.fetch_pdf.return_value = BrowserTaskOutcome("not_found")
    assert adapter.fetch(REQUEST) is None
    assert adapter.fetch(FullTextRequest("paper", TITLE, ())) is None


@pytest.mark.parametrize("reason", ["captcha", "sign-in"])
def test_real_workflow_pauses_and_preserves_tab_then_resumes(tmp_path, monkeypatch, reason):
    monkeypatch.setattr(BROWSER, "detect_local_browser", lambda: BrowserBinary("Desktop", tmp_path))
    browser = Mock()
    browser.create_target.return_value = "tab"
    session = browser.attach.return_value
    initial = ["about:blank", "complete", None]
    session.evaluate.side_effect = [initial, ["https://example.edu/login", "complete", reason]]
    monkeypatch.setattr(BROWSER, "CdpBrowser", Mock(return_value=browser))
    manager = LocalAcademicBrowser(tmp_path, min_interval_seconds=0)
    assert manager.fetch_pdf("paper", DOI, TITLE) == BrowserTaskOutcome("attention", reason=reason)
    assert manager.status().attention_reason == reason
    browser.close_target.assert_not_called()
    browser.activate_target.assert_called_once_with("tab")
    assert manager.open_portal("focus")
    assert manager.fetch_pdf("other", DOI, TITLE).status == "attention"
    assert session.navigate.call_count == 1
    session.evaluate.side_effect = None
    session.evaluate.return_value = ["https://example.org/article", "complete", None]
    session.wait_for_download.return_value = (PDF,)
    assert manager.fetch_pdf("paper", DOI, TITLE) == BrowserTaskOutcome("ok", PDF)
    browser.close_target.assert_called_once_with("tab")
    assert manager.status().attention_reason is None
    manager.close()
    browser.close.assert_called_once()


def test_zero_config_sso_wayf_or_paywall_raises_sign_in_and_keeps_tab(tmp_path, monkeypatch):
    monkeypatch.setattr(BROWSER, "detect_local_browser", lambda: BrowserBinary("Desktop", tmp_path))
    browser = Mock()
    browser.create_target.return_value = "wayf-tab"
    session = browser.attach.return_value
    session.wait_for_download.return_value = ()
    # checkpoint initial -> settle article -> _check -> dismiss_cookie_banners ->
    # discover OA ([]) -> looks_logged_out (True) -> click_sso_entry (True) -> settle wayf ->
    # has_institution_picker (True) -> BrowserAttention("sign-in")
    session.evaluate.side_effect = [
        ["about:blank", "complete", None],
        ["https://publisher.example/article", "complete", None],
        ["https://publisher.example/article", "complete", None],
        False,
        [],
        True,
        True,
        ["https://wayf.publisher.example/select", "complete", None],
        True,
    ]
    monkeypatch.setattr(BROWSER, "CdpBrowser", Mock(return_value=browser))
    manager = LocalAcademicBrowser(tmp_path, min_interval_seconds=0)
    assert manager.fetch_pdf("paper", DOI, TITLE) == BrowserTaskOutcome(
        "attention", reason="sign-in"
    )
    browser.close_target.assert_not_called()
    browser.activate_target.assert_called_once_with("wayf-tab")
    manager.close()


def test_oa_fast_path_downloads_without_touching_sso(tmp_path, monkeypatch):
    monkeypatch.setattr(BROWSER, "detect_local_browser", lambda: BrowserBinary("Desktop", tmp_path))
    browser = Mock()
    browser.create_target.return_value = "oa-tab"
    session = browser.attach.return_value
    fetched = False

    def evaluate(script: str, *, await_promise: bool = False):
        nonlocal fetched
        if "location.href, document.readyState, reason" in script:
            return ["https://publisher.example/oa-article", "complete", None]
        if "citation_pdf_url" in script:
            return ["https://publisher.example/oa-article.pdf"]
        if "await fetch(" in script:
            fetched = True
            return True
        if "institutional login" in script:
            raise AssertionError("OA fast path should not probe or click SSO")
        return False

    session.evaluate.side_effect = evaluate
    session.wait_for_download.side_effect = lambda _t, _c: (PDF,) if fetched else ()
    monkeypatch.setattr(BROWSER, "CdpBrowser", Mock(return_value=browser))
    manager = LocalAcademicBrowser(tmp_path, min_interval_seconds=0)
    assert manager.fetch_pdf("paper", DOI, TITLE) == BrowserTaskOutcome("ok", PDF)
    assert fetched is True
    browser.close_target.assert_called_once_with("oa-tab")
    manager.close()


def test_disabled_browser_never_launches(tmp_path, monkeypatch):
    launch = Mock()
    monkeypatch.setattr(BROWSER, "CdpBrowser", launch)
    monkeypatch.setenv("LITGLEANER_DISABLE_ACADEMIC_BROWSER", "1")
    browser = LocalAcademicBrowser(tmp_path)
    assert browser.status().available is False
    assert browser.fetch_pdf("paper", DOI, TITLE).status == "not_found"
    assert not browser.open_portal()
    launch.assert_not_called()
