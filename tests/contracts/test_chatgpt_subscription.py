from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlencode, urlsplit
from uuid import UUID

import httpx
import pytest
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
from tests.e2e.test_model_settings import MemorySecrets

from litgleaner.adapters.llm.chatgpt_plan import ChatGPTPlanLLM
from litgleaner.domain.errors import (
    AuthFailed,
    BudgetExceeded,
    InvalidRequest,
    RateLimited,
    TransientError,
)
from litgleaner.infra import chatgpt_oauth
from litgleaner.infra.chatgpt_oauth import OPENAI_CHATGPT_PLAN_SECRET, ChatGPTLogin, ChatGPTTokens
from litgleaner.infra.chatgpt_quota import ChatGPTQuota
from litgleaner.ports.llm import LLMRequest, StreamDone, StructuredDone, TextRequest

SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "additionalProperties": False,
    "required": ["ok"],
}
REQUEST = LLMRequest("ask", "configured", "Instruction", "Prompt", SCHEMA)


@pytest.fixture
def subscription(tmp_path):
    peer = OAuthPeer()
    store = MemorySecrets()
    tokens = ChatGPTTokens(
        store, AUTH_OPTIONS, directory=tmp_path, clock=lambda: peer.now, transport=peer.transport
    )
    login = ChatGPTLogin(tokens, tmp_path)
    yield peer, store, tokens, login
    login.cancel()


@pytest.fixture
def callback(monkeypatch):
    servers = []

    def create(handler):
        server = MemoryLoopback(handler)
        servers.append(server)
        return server

    monkeypatch.setattr(chatgpt_oauth, "OAuthLoopback", create)
    return lambda url: servers[-1].callback(urlsplit(url).path + "?" + urlsplit(url).query)


def authorize(login, peer, send):
    launch = login.start()
    peer.auth = params(launch.auth_url)
    assert peer.auth["state"] == launch.state
    assert peer.auth["code_challenge_method"] == "S256"
    assert "chatgpt.tokens.use.direct" in peer.auth["scope"].split()
    assert peer.auth["resource"] == "https://api.openai.com/v1"
    assert UUID(peer.auth["ext_agent_host_id"]).version == 4
    assert login.status().login_in_progress
    redirect = peer.auth["redirect_uri"]
    assert urlsplit(redirect).hostname == "127.0.0.1"
    assert not send(f"{redirect}?state=wrong&code=fixture-code")
    assert login.status().login_in_progress and peer.forms == []
    query = urlencode({"state": launch.state, "code": "fixture-code", "client_id": CLIENT})
    assert send(f"{redirect}?{query}")
    assert not login.status().login_in_progress


def test_pkce_registration_refresh_and_logout(subscription, callback):
    peer, store, tokens, login = subscription
    authorize(login, peer, callback)
    assert peer.auth["client_id"] == "dynamic_agent_client"
    assert peer.auth["agent_name_hint"] == "LitGleaner"
    assert login.status().logged_in and tokens.access_token() == ACCESS
    assert ACCESS in store.values[OPENAI_CHATGPT_PLAN_SECRET]
    host = peer.auth["ext_agent_host_id"]
    assert (not login.logout().logged_in) and OPENAI_CHATGPT_PLAN_SECRET not in store.values
    assert peer.revocations == [REFRESH]
    peer.forms.clear()
    authorize(login, peer, callback)
    assert peer.auth["client_id"] == CLIENT and peer.auth["ext_agent_host_id"] == host

    peer.now += 11
    with ThreadPoolExecutor(4) as pool:
        assert set(pool.map(lambda _: tokens.access_token(), range(4))) == {f"{ACCESS}-refreshed"}
    assert [form["grant_type"] for form in peer.forms] == ["authorization_code", "refresh_token"]
    assert f"{REFRESH}-rotated" in store.values[OPENAI_CHATGPT_PLAN_SECRET]
    peer.now += 3601
    peer.revoked = True
    with pytest.raises(AuthFailed, match="subscription_token_invalid"):
        tokens.access_token()
    assert not login.status().logged_in and OPENAI_CHATGPT_PLAN_SECRET not in store.values


def test_pkce_over_loopback_socket(subscription):
    peer, _, tokens, login = subscription
    with httpx.Client(timeout=3, trust_env=False) as client:
        authorize(login, peer, lambda url: client.get(url).status_code == 200)
    assert tokens.access_token() == ACCESS


def test_signed_identity_with_wrong_nonce_never_stores_tokens(subscription, callback):
    peer, store, _, login = subscription
    peer.wrong_nonce = True
    authorize(login, peer, callback)
    assert not login.status().logged_in and login.status().error == "subscription_login_failed"
    assert store.writes == []


def test_provider_revocation_failure_still_removes_local_tokens(subscription, callback):
    peer, store, _, login = subscription
    authorize(login, peer, callback)
    peer.revocation_status = 503
    result = login.logout()
    assert not result.logged_in and result.error == "subscription_revocation_unconfirmed"
    assert peer.revocations == [REFRESH, REFRESH]
    assert OPENAI_CHATGPT_PLAN_SECRET not in store.values


def test_responses_stream_and_persisted_daily_limit(subscription, callback, tmp_path):
    auth, _, tokens, login = subscription
    authorize(login, auth, callback)
    peer = ResponsesPeer()
    options = {
        "base_url": API_URL,
        "max_calls_per_day": 3,
        "prices": {"configured": (10, 50)},
        "extra_body": {"store": True, "stream": False, "temperature": 1, "tools": [{}]},
    }
    quota = ChatGPTQuota(tmp_path, "personal")
    llm = ChatGPTPlanLLM(
        "personal", options, tokens.access_token, quota.reserve, transport=peer.transport
    )
    assert [model.id for model in llm.list_models()] == ["visible"]
    assert llm.price("configured") is None
    result = llm.complete(REQUEST)
    assert result.data == {"ok": True}
    assert (result.input_tokens, result.output_tokens, result.cost_usd) == (12, 3, None)
    auth.now += 11
    structured = list(llm.complete_stream(REQUEST))[-1]
    assert isinstance(structured, StructuredDone) and structured.response == result
    text = list(llm.stream(TextRequest("translate", "configured", "Translate", "Prompt")))[-1]
    assert isinstance(text, StreamDone) and text.error is None and text.cost_usd is None
    assert peer.bodies[0]["instructions"] == "Instruction"
    assert peer.bodies[0]["text"]["format"] == {
        "type": "json_schema",
        "name": "ask",
        "schema": SCHEMA,
        "strict": True,
    }
    assert "text" not in peer.bodies[-1] and peer.headers[-1] == f"Bearer {ACCESS}-refreshed"
    rebuilt = ChatGPTPlanLLM(
        "personal",
        options,
        tokens.access_token,
        ChatGPTQuota(tmp_path, "personal").reserve,
        transport=peer.transport,
    )
    with pytest.raises(BudgetExceeded, match="subscription_daily_call_limit"):
        rebuilt.complete(REQUEST)
    with pytest.raises(InvalidRequest, match="subscription_background_task_unsupported"):
        list(rebuilt.stream(TextRequest("review", "configured", "Instruction", "Prompt")))
    assert len(peer.bodies) == 3


@pytest.mark.parametrize(
    "mode,exception,code",
    [
        ("revoked", AuthFailed, "subscription_token_invalid"),
        ("quota", RateLimited, "subscription_quota_exceeded"),
        ("truncated", TransientError, "subscription_stream_incomplete"),
    ],
)
def test_provider_failures_are_classified_and_redacted(mode, exception, code):
    peer = ResponsesPeer()
    if mode == "revoked":
        peer.status = 401
    elif mode == "quota":
        peer.stream_error = "subscription_sharing_usage_limit_exceeded"
    else:
        peer.truncated = True
    llm = ChatGPTPlanLLM(
        "personal",
        {"base_url": API_URL},
        lambda: ACCESS,
        lambda _: None,
        transport=peer.transport,
    )
    with pytest.raises(exception) as failure:
        llm.complete(REQUEST)
    assert str(failure.value) == code
