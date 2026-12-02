import time
from urllib.parse import urlencode

import httpx
import pytest

from litgleaner.infra import chatgpt_oauth
from litgleaner.infra.chatgpt_oauth import OPENAI_CHATGPT_PLAN_SECRET
from litgleaner.infra.config import CHATGPT_PLAN_PROTOCOL, load_config
from tests.contracts.chatgpt_subscription_peer import (
    ACCESS,
    API_URL,
    AUTH_OPTIONS,
    CLIENT,
    REFRESH,
    MemoryLoopback,
    OAuthPeer,
    ResponsesPeer,
    params,
)
from tests.e2e.test_model_settings import SETTINGS, connected

AUTH = f"{SETTINGS}/chatgpt"
DRAFT = {"provider": "personal", "protocol": CHATGPT_PLAN_PROTOCOL, "model": "visible"}


@pytest.fixture
def model_runtime(harness, monkeypatch):
    def offline(_transport, request):
        if request.url.path == "/api/hello":
            return httpx.Response(200, json={"name": "magpie"})
        raise httpx.ConnectError("offline", request=request)

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", offline)
    monkeypatch.setenv("LITGLEANER_MAGPIE_SETTINGS", str(harness.root / "absent"))
    ui = connected(harness)
    yield ui
    ui.client.close()


@pytest.mark.parametrize("task", ["triage", "extract", "assess", "relate", "review"])
def test_setup_rejects_background_tasks_before_login_or_model_io(model_runtime, task):
    client = model_runtime.client
    for response in (
        client.put(SETTINGS, json={**DRAFT, "tasks": [task]}),
        client.post(f"{SETTINGS}/test", json={**DRAFT, "tasks": ["ask", task]}),
    ):
        assert response.status_code == 422
        assert response.json()["detail"] == "subscription_background_task_unsupported"
    assert not model_runtime.secrets.writes


def test_model_settings_advertises_gateway_and_requires_subscription_login(model_runtime):
    client = model_runtime.client
    view = client.get(SETTINGS).json()
    assert view["local_gateway"] == {
        "name": "Magpie",
        "port": 3425,
        "base_url": "http://127.0.0.1:3425/v1",
        "suggested_api_key": "magpie-litgleaner",
    }
    status = client.get(f"{AUTH}/status").json()
    assert view["subscription_auth"] == status
    assert not status["logged_in"] and not status["login_in_progress"]
    assert set(status["allowed_tasks"]) == {
        "ask",
        "translate",
        "guide",
        "principle",
        "evaluate",
        "draft",
        "profile",
        "map",
        "outline",
    }
    for response in (
        client.put(SETTINGS, json={**DRAFT, "tasks": ["ask"]}),
        client.post(f"{SETTINGS}/test", json={**DRAFT, "tasks": ["translate"]}),
        client.post(f"{SETTINGS}/list", json={key: DRAFT[key] for key in ("provider", "protocol")}),
    ):
        assert response.status_code == 422
        assert response.json()["detail"] == "subscription_login_required"


@pytest.fixture
def signed_in_runtime(harness, monkeypatch):
    auth, inference = OAuthPeer(), ResponsesPeer()
    auth.now = time.time()
    config = {"adapter": CHATGPT_PLAN_PROTOCOL, "options": {**AUTH_OPTIONS, "base_url": API_URL}}
    harness.edit_yaml("llm.yaml", lambda data: data["providers"].update(personal=config))
    calls = []

    def open_loopback(callback):
        server = MemoryLoopback(callback)
        calls.append(server)
        return server

    def offline(_transport, request):
        if request.url.host == "auth.example.test":
            return auth.handle(request)
        if request.url.host == "inference.example.test":
            return inference.handle(request)
        raise httpx.ConnectError("offline", request=request)

    monkeypatch.setattr(chatgpt_oauth, "OAuthLoopback", open_loopback)
    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", offline)
    ui = connected(harness)
    try:
        assert ui.client.post(f"{AUTH}/login", headers={"X-CSRF-Token": ""}).status_code == 403
        response = ui.client.post(f"{AUTH}/login")
        assert response.status_code == 200
        launch = response.json()
        auth.auth = params(launch["auth_url"])
        assert auth.auth["state"] == launch["state"]
        assert ui.client.get(f"{AUTH}/status").json()["login_in_progress"]
        query = urlencode({"code": "fixture-code", "state": launch["state"], "client_id": CLIENT})
        assert calls[0].callback(f"/oauth/callback?{query}")
        assert ui.client.get(f"{AUTH}/status").json()["logged_in"]
        yield ui, inference
    finally:
        ui.runtime.cancel_subscription_login()
        ui.client.close()


def test_oauth_settings_save_probe_and_logout_use_secret_store(signed_in_runtime):
    ui, peer = signed_in_runtime
    body = {**DRAFT, "tasks": ["ask"], "input_price": 10, "output_price": 20}
    assert ui.client.get(SETTINGS).json()["local_gateway"] is None
    probe = ui.client.post(f"{SETTINGS}/test", json=body)
    assert probe.status_code == 200
    assert probe.json()["ok"] and probe.json()["cost_usd"] is None
    assert probe.json()["estimated_usd"] is None
    assert peer.headers == [f"Bearer {ACCESS}"]
    saved = ui.client.put(SETTINGS, json=body)
    assert saved.status_code == 200
    provider = next(item for item in saved.json()["providers"] if item["name"] == "personal")
    assert provider["credential_set"] and provider["credential_last_four"] is None
    task = next(item for item in saved.json()["tasks"] if item["task"] == "ask")
    assert task["ready"] and task["input_price"] is None and task["output_price"] is None
    config_dir = ui.harness.root / "config"
    assert load_config(config_dir).llm.tasks["ask"].provider == "personal"
    overlay = (config_dir / "llm.local.yaml").read_text(encoding="utf-8")
    assert ACCESS not in overlay + saved.text + probe.text
    assert REFRESH not in overlay + saved.text + probe.text
    assert OPENAI_CHATGPT_PLAN_SECRET in ui.secrets.values
    assert ui.harness.ctx.store.runs.llm_unpriced_tokens_since("2020-01-01") == 15
    assert ui.client.post(f"{AUTH}/logout", headers={"X-CSRF-Token": ""}).status_code == 403
    assert not ui.client.post(f"{AUTH}/logout").json()["logged_in"]
    assert OPENAI_CHATGPT_PLAN_SECRET not in ui.secrets.values
    assert not next(
        item for item in ui.client.get(SETTINGS).json()["tasks"] if item["task"] == "ask"
    )["ready"]
