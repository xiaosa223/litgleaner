import os
from dataclasses import replace
from datetime import timedelta
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from litgleaner.adapters.fulltext.academic_browser import AcademicBrowserFullText
from litgleaner.application import inbox
from litgleaner.application.institutional_pdf import InstitutionalPdfStage
from litgleaner.application.job_runner import run_stage
from litgleaner.infra.academic_browser import LocalAcademicBrowser
from litgleaner.infra.config import load_config
from litgleaner.ports.browser_bridge import BrowserTaskOutcome
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from litgleaner.service import Service
from tests.e2e.conftest import paper
from tests.helpers.pdf import make_pdf

API = "/api/academic-browser"
ORIGIN = "http://127.0.0.1:48523"


@pytest.fixture
def academic_api(harness, tmp_path, monkeypatch):
    monkeypatch.setenv("LITGLEANER_DISABLE_ACADEMIC_BROWSER", "1")
    browser = LocalAcademicBrowser(tmp_path)
    ctx = replace(harness.ctx, academic_browser=browser)
    app = create_app(ctx, LocalSecurity(48523, launch_token="test"), None)
    with TestClient(app, base_url=ORIGIN) as client:
        assert client.get(f"{API}/status").status_code == 401
        client.get("/launch?token=test")
        token = client.get("/api/session").json()["csrf_token"]
        yield client, browser, {"Origin": ORIGIN, "X-CSRF-Token": token}


def test_school_search_and_settings_persist_with_patch_semantics(academic_api, tmp_path):
    client, browser, headers = academic_api
    status = client.get(f"{API}/status").json()
    assert status["auto_launch"] and not status["running"]
    assert not status["available"]
    entries = client.get(f"{API}/schools", params={"q": "中国科学技术大学", "limit": 1}).json()
    assert entries[0]["name"] == "中国科学技术大学"
    assert client.put(f"{API}/settings", json={"school": entries[0]["name"]}).status_code == 403
    response = client.put(
        f"{API}/settings",
        headers=headers,
        json={
            "school": entries[0]["name"],
            "institution": "USTC",
            "carsi_enabled": True,
            "auto_launch": False,
        },
    )
    assert response.status_code == 200
    assert response.json()["webvpn_host"] == "wvpn.ustc.edu.cn"
    invalid = client.put(
        f"{API}/settings", headers=headers, json={"webvpn_host": "https://127.0.0.1"}
    )
    assert invalid.status_code == 422
    assert browser.status().school == entries[0]["name"]
    saved = client.put(f"{API}/settings", headers=headers, json={"institution": None}).json()
    assert saved["institution"] is None and saved["carsi_enabled"] and not saved["auto_launch"]
    assert LocalAcademicBrowser(tmp_path).status() == browser.status()
    if os.name != "nt":
        assert (tmp_path / "academic-browser.json").stat().st_mode & 0o777 == 0o600


def test_open_dispatches_only_authenticated_known_targets(academic_api, monkeypatch):
    client, browser, headers = academic_api
    opened = Mock(return_value=True)
    monkeypatch.setattr(browser, "open_portal", opened)
    assert client.post(f"{API}/open", json={"target": "focus"}).status_code == 403
    assert client.post(f"{API}/open", json={"target": "other"}, headers=headers).status_code == 422
    assert client.post(f"{API}/open", json={"target": "focus"}, headers=headers).json() == {
        "ok": True
    }
    opened.assert_called_once_with("focus")


def test_service_stop_closes_the_dedicated_browser(harness):
    browser = Mock()
    ctx = replace(harness.ctx, academic_browser=browser)
    service = Service(load_config(harness.root / "config"), ctx, static_dir=None)
    service.stop()
    browser.close.assert_called_once_with()


def test_institutional_request_preserves_pending_attention(harness):
    title = "Academic Browser Contract Article"
    harness.write_papers([paper(title, 5)])
    target = inbox.add_identifier(harness.ctx, "10.1000/academic-browser-contract-article")
    browser = Mock()
    browser.fetch_pdf.return_value = BrowserTaskOutcome("attention", reason="sign-in")
    provider = AcademicBrowserFullText(browser, {})
    now = harness.ctx.clock()
    ctx = replace(harness.ctx, fulltext=(), institutional_fulltext=provider, clock=lambda: now)
    app = create_app(ctx, LocalSecurity(48523, launch_token="test"), None)
    with TestClient(app, base_url=ORIGIN) as client:
        client.get("/launch?token=test")
        token = client.get("/api/session").json()["csrf_token"]
        endpoint = f"/api/papers/{target.paper_id}/institutional-pdf"
        assert client.post(endpoint, headers={"X-CSRF-Token": token}).json()["status"] == "pending"
        run_stage(ctx, InstitutionalPdfStage())
        assert client.get(endpoint).json()["status"] == "pending"
        assert browser.fetch_pdf.call_count == 1
        state = ctx.store.jobs.get(f"institutional_pdf:{target.paper_id}")
        assert state is not None and state.last_error.startswith("WaitingForWork:")
        content = make_pdf([[title]])
        browser.fetch_pdf.return_value = BrowserTaskOutcome("ok", content)
        now += timedelta(seconds=31)
        run_stage(ctx, InstitutionalPdfStage())
        assert client.get(endpoint).json()["status"] == "ready"
        assert client.get(f"/api/papers/{target.paper_id}/pdf").content == content
