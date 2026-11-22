from threading import Event, Thread

import httpx
import pytest
from tests.e2e import conftest as demo_config
from tests.e2e.test_model_settings import MemorySecrets, connected

from litgleaner import bootstrap, service_models
from litgleaner.adapters.llm.local_agent import LocalAgentInfo
from litgleaner.adapters.llm.openai import OpenAIChatLLM
from litgleaner.domain.hashing import stable_hash
from litgleaner.infra.config import load_config
from litgleaner.ports.llm import LLMResponse, StreamDone, StructuredDone

PATH = "/api/answerers"
harness = demo_config.harness


def _configure(llm):
    llm["providers"].update(
        {
            "ready": {
                "adapter": "openai_chat",
                "credentials_env": ["READY_KEY"],
                "options": {
                    "base_url": "https://catalog.test/v1",
                    "prices": {"priced": [1, 3], "catalogued": None},
                },
            },
            "missing": {"adapter": "openai_chat", "credentials_env": ["MISSING_KEY"]},
            "disabled": {"adapter": "fake_llm", "enabled": False},
        }
    )
    llm["tasks"]["ask"] = {
        "provider": "main",
        "model": "original",
        "prompt": "ask",
        "daily_budget_usd": 0.4,
    }
    llm["tasks"]["guide"] = {"provider": "ready", "model": "from-task", "prompt": "guide"}
    llm["local_agents"] = {"disabled": ["disabled-agent"]}


class CatalogPeer:
    def __init__(self):
        self.calls = []
        self.fail = False
        self.runtime = None

    def handle(self, request):
        assert request.method == "GET" and request.url.path.endswith("/models")
        observed = []
        reader = Thread(target=lambda: observed.append(self.runtime.snapshot()), daemon=True)
        reader.start()
        reader.join(timeout=1)
        assert observed, "The catalog request must run outside the runtime lock"
        self.calls.append(request)
        if self.fail:
            return httpx.Response(403, json={"detail": "private upstream message"})
        return httpx.Response(
            200, json={"data": [{"id": "catalogued", "reasoning_levels": ["medium", "high"]}]}
        )

    def build(self, args):
        return OpenAIChatLLM(
            args.name,
            args.options,
            args.secret("READY_KEY"),
            transport=httpx.MockTransport(self.handle),
        )


@pytest.fixture
def ui(harness, monkeypatch):
    harness.edit_yaml("llm.yaml", _configure)
    peer = CatalogPeer()
    secrets = MemorySecrets()
    secrets.set("READY_KEY", "catalog-fixture-key")
    monkeypatch.setitem(bootstrap.LLMS, "openai_chat", peer.build)
    agents = (
        LocalAgentInfo(
            "codex", "Local Agent", True, "/cli", "1", True, "", ("listed",), "default-choice"
        ),
        LocalAgentInfo("disabled-agent", "Disabled", True, "/cli", "1", True, ""),
        LocalAgentInfo("missing", "Missing", False, None, None, True, ""),
        LocalAgentInfo("unsupported", "Unsupported", True, "/cli", "1", False, ""),
    )
    monkeypatch.setattr(service_models, "discover_agents", lambda: agents)
    result = connected(harness, secrets)
    result.peer = peer
    peer.runtime = result.runtime
    yield result
    result.client.close()


def _sources(response):
    assert response.status_code == 200, response.text
    return {source["id"]: source for source in response.json()["sources"]}


def _put(ui, source, model=None, effort=None):
    return ui.client.put(
        f"{PATH}/current", json={"source": source, "model": model, "effort": effort}
    )


def test_catalog_merges_models_filters_sources_and_refreshes(ui):
    response = ui.client.get(PATH)
    sources = _sources(response)
    assert set(sources) == {"agent:codex", "api:main", "api:ready"}
    assert response.json()["current"] == {"source": "api:main", "model": "original", "effort": None}
    assert sources["api:main"]["demonstration"]
    ready = sources["api:ready"]
    assert ready["protocol"] == "openai_chat" and ready["custom_model"] and not ready["error"]
    assert ready["models"] == [
        {"id": "catalogued", "label": "catalogued", "efforts": ["medium", "high"]},
        {"id": "priced", "label": "priced", "efforts": []},
        {"id": "from-task", "label": "from-task", "efforts": []},
    ]
    agent = sources["agent:codex"]
    assert agent["default_model"] == "default-choice" and agent["custom_model"]
    assert [model["id"] for model in agent["models"]] == ["listed", "default-choice"]
    assert all(model["efforts"] == ["low", "medium", "high", "xhigh"] for model in agent["models"])
    assert ui.client.get(PATH).json() == response.json()
    assert len(ui.peer.calls) == 1
    ui.peer.fail = True
    refreshed = _sources(ui.client.get(PATH, params={"refresh": True}))["api:ready"]
    assert refreshed["error"] == "model_catalog_unavailable"
    assert [model["id"] for model in refreshed["models"]] == ["catalogued", "priced", "from-task"]
    assert len(ui.peer.calls) == 2


def test_catalog_cache_expires_after_600_seconds(ui, monkeypatch):
    elapsed = [0.0]
    monkeypatch.setattr("litgleaner.infra.answerer_settings.monotonic", lambda: elapsed[0])
    _sources(ui.client.get(PATH))
    elapsed[0] = 599
    _sources(ui.client.get(PATH))
    assert len(ui.peer.calls) == 1
    elapsed[0] = 600
    assert (
        _put(ui, "api:ready", "catalogued", "high").json()["detail"]
        == "answerer_effort_unsupported"
    )
    assert len(ui.peer.calls) == 1
    _sources(ui.client.get(PATH))
    assert len(ui.peer.calls) == 2


def test_select_uses_cached_efforts_and_preserves_route_snapshots(ui):
    path = ui.harness.root / "config" / "llm.local.yaml"
    before = load_config(path.parent).llm
    assert (
        _put(ui, "api:ready", "catalogued", "high").json()["detail"]
        == "answerer_effort_unsupported"
    )
    assert not ui.peer.calls
    selected = _put(ui, "agent:codex", effort="medium")
    assert selected.status_code == 200, selected.text
    assert selected.json()["current"] == {
        "source": "agent:codex",
        "model": None,
        "effort": "medium",
    }
    assert load_config(path.parent).llm.tasks == before.tasks
    old_context = ui.runtime.snapshot()
    assert old_context.llm.require_route("ask").model == "default"
    _sources(ui.client.get(PATH))
    previous = path.read_bytes()
    selected = _put(ui, "api:ready", "catalogued", "high")
    assert selected.status_code == 200, selected.text
    assert selected.json()["current"] == {
        "source": "api:ready",
        "model": "catalogued",
        "effort": "high",
    }
    assert path.with_suffix(".yaml.bak").read_bytes() == previous
    after = load_config(path.parent).llm
    assert after.tasks["ask"].daily_budget_usd == 0.4
    assert after.tasks["ask"].prompt == before.tasks["ask"].prompt
    assert after.tasks["translate"] == before.tasks["translate"]
    assert (
        after.local_agents.selected
        is after.local_agents.model
        is after.local_agents.reasoning_effort
        is None
    )
    assert after.local_agents.disabled == before.local_agents.disabled
    assert old_context.llm.require_route("ask").model == "default"
    assert ui.runtime.snapshot().llm.require_route("ask").reasoning_effort == "high"
    assert len(ui.peer.calls) == 1
    assert _put(ui, "api:ready", "org/model@preview+test").status_code == 200


@pytest.mark.parametrize(
    ("source", "model", "effort", "detail"),
    [
        ("other:ready", "any", None, "answerer_unknown"),
        ("api:not-configured", "any", None, "answerer_unknown"),
        ("api:missing", "any", None, "answerer_unknown"),
        ("api:disabled", "any", None, "answerer_unknown"),
        ("agent:unknown", None, None, "answerer_unknown"),
        ("agent:disabled-agent", None, None, "answerer_unavailable"),
        ("agent:missing", None, None, "answerer_unavailable"),
        ("agent:unsupported", None, None, "answerer_unavailable"),
        ("api:ready", None, None, "answerer_model_invalid"),
        ("api:ready", "from-task", "low", "answerer_effort_unsupported"),
        ("api:ready", "catalogued", "xhigh", "answerer_effort_unsupported"),
    ],
)
def test_invalid_selection_leaves_file_and_runtime_untouched(ui, source, model, effort, detail):
    _sources(ui.client.get(PATH))
    path = ui.harness.root / "config" / "llm.local.yaml"
    before, snapshot = path.read_bytes(), ui.runtime.snapshot()
    response = _put(ui, source, model, effort)
    assert response.status_code == 422 and response.json()["detail"] == detail
    assert path.read_bytes() == before and ui.runtime.snapshot() is snapshot
    assert len(ui.peer.calls) == 1


def test_favorites_persist_unavailable_sources_without_rebuilding_gateway(ui):
    path = ui.harness.root / "config" / "llm.local.yaml"
    before, snapshot = path.read_bytes(), ui.runtime.snapshot()
    favorites = [{"source": "api:unavailable", "model": "custom model"}]
    response = ui.client.put(f"{PATH}/favorites", json={"favorites": favorites})
    assert response.status_code == 200, response.text
    assert response.json()["favorites"] == favorites
    assert path.with_suffix(".yaml.bak").read_bytes() == before
    assert load_config(path.parent).llm.favorite_models[0].model == "custom model"
    assert ui.runtime.snapshot().llm is snapshot.llm
    assert not ui.peer.calls
    saved = path.read_bytes()
    for invalid in (favorites * 2, [{"source": "unknown:bad", "model": "custom"}], favorites * 51):
        assert ui.client.put(f"{PATH}/favorites", json={"favorites": invalid}).status_code == 422
        assert path.read_bytes() == saved


def test_answerer_writes_check_disk_conflicts_and_csrf(ui):
    path = ui.harness.root / "config" / "llm.local.yaml"
    external = path.read_bytes() + b"\n# external edit\n"
    path.write_bytes(external)
    snapshot = ui.runtime.snapshot()
    for suffix, body in (
        ("current", {"source": "api:ready", "model": "custom"}),
        ("favorites", {"favorites": []}),
    ):
        response = ui.client.put(f"{PATH}/{suffix}", json=body)
        assert response.status_code == 422
        assert response.json()["detail"] == "model_settings_changed_on_disk"
    assert path.read_bytes() == external and ui.runtime.snapshot() is snapshot
    del ui.client.headers["X-CSRF-Token"]
    assert _put(ui, "api:ready", "custom").status_code == 403
    assert ui.client.put(f"{PATH}/favorites", json={"favorites": []}).status_code == 403
    ui.client.cookies.clear()
    assert ui.client.get(PATH).status_code == 401


def test_provider_fingerprint_uses_legacy_payload_when_effort_is_unset(ui):
    ui.harness.edit_yaml(
        "llm.yaml", lambda llm: llm["tasks"]["translate"].update(reasoning_effort="low")
    )
    config = load_config(ui.harness.root / "config")
    ctx = ui.runtime.snapshot()
    original = bootstrap.build_llm(
        config, ctx.store, ctx.clock, ui.secrets, allow_missing_keys=True
    )
    provider = config.llm.providers["main"]
    payload = {"name": "main", "adapter": provider.adapter, "options": dict(provider.options)}
    try:
        assert original.require_route("ask").provider_version == stable_hash(payload)
        translate = original.require_route("translate")
        assert translate.reasoning_effort == "low"
        assert translate.provider_version == stable_hash({**payload, "reasoning_effort": "low"})
    finally:
        for client in {route.llm for route in original.routes.values()}:
            client.close()


def test_rebuilt_gateway_forwards_selected_effort_on_all_request_paths(ui, monkeypatch):
    _sources(ui.client.get(PATH))
    assert _put(ui, "api:ready", "catalogued", "high").status_code == 200
    gateway = ui.runtime.snapshot().llm
    client = gateway.require_route("ask").llm
    response = LLMResponse({}, "catalogued", 1, 1, None)
    requests = []

    def complete(request):
        requests.append(request)
        return response

    def complete_stream(request):
        requests.append(request)
        yield StructuredDone(response)

    def stream(request):
        requests.append(request)
        yield StreamDone("catalogued", 1, 1, None)

    monkeypatch.setattr(client, "complete", complete)
    monkeypatch.setattr(client, "complete_stream", complete_stream)
    monkeypatch.setattr(client, "stream", stream)
    gateway.call("ask", {}, "question", {})
    list(gateway.complete_stream("ask", {}, "question", {}))
    list(gateway.stream("ask", {}, "question"))
    assert [request.reasoning_effort for request in requests] == ["high"] * 3


def test_select_creates_ask_when_absent(harness, monkeypatch):
    monkeypatch.setattr(service_models, "discover_agents", tuple)
    ui = connected(harness)
    try:
        response = ui.client.get(PATH)
        _sources(response)
        assert response.json()["current"] == {"source": None, "model": None, "effort": None}
        selected = _put(ui, "api:main", "demo-model")
        assert selected.status_code == 200, selected.text
        ask = load_config(harness.root / "config").llm.tasks["ask"]
        assert ask.prompt == "ask" and ask.daily_budget_usd is None
        assert ui.runtime.snapshot().llm.require_route("ask").model == "demo-model"
    finally:
        ui.client.close()


def _blocking_discovery(monkeypatch, agents):
    release, entered = Event(), Event()
    calls = []

    def discover():
        calls.append(1)
        entered.set()
        assert release.wait(5)
        return agents

    monkeypatch.setattr(service_models, "discover_agents", discover)
    return release, entered, calls


def test_agent_discovery_runs_once_and_never_blocks_other_settings(ui, monkeypatch):
    agents = (LocalAgentInfo("codex", "Codex", True, "/cli", "1", True, ""),)
    release, entered, calls = _blocking_discovery(monkeypatch, agents)
    views = []
    readers = [
        Thread(target=lambda: views.append(ui.runtime.answerers_view(refresh=True)), daemon=True),
        Thread(target=lambda: views.append(ui.runtime.agents_view()), daemon=True),
    ]
    readers[0].start()
    assert entered.wait(2)
    readers[1].start()
    snapshot = []
    probe = Thread(target=lambda: snapshot.append(ui.runtime.snapshot()), daemon=True)
    probe.start()
    probe.join(timeout=1)
    assert snapshot, "Agent discovery must not hold the runtime lock"
    assert ui.client.get("/api/settings/models").status_code == 200
    release.set()
    for reader in readers:
        reader.join(timeout=5)
    assert len(views) == 2 and len(calls) == 1


def test_warm_discovers_agents_and_lists_models_before_the_first_request(ui, monkeypatch):
    agents = (LocalAgentInfo("codex", "Codex", True, "/cli", "1", True, ""),)
    calls = []
    monkeypatch.setattr(service_models, "discover_agents", lambda: calls.append(1) or agents)
    ui.runtime.warm()
    before = len(ui.peer.calls)
    assert calls == [1] and before == 1
    sources = _sources(ui.client.get(PATH))
    assert "agent:codex" in sources and "api:ready" in sources
    assert calls == [1] and len(ui.peer.calls) == before
