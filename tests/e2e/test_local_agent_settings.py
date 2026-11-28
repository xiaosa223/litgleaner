"""本机助手设置、恢复 API 及论文/记忆问答的协议验收。"""

from dataclasses import replace
from types import SimpleNamespace

import pytest

from litgleaner import bootstrap, service_agents, service_models
from litgleaner.application import qa
from litgleaner.domain.reading import NewAnnotation
from litgleaner.infra.config import load_config
from litgleaner.ports.llm import LLMResponse
from tests.e2e.qa_thread_helpers import paper_thread
from tests.e2e.test_model_settings import connected, draft
from tests.e2e.test_qa_memory_retrieval import MAIN, _paper

PATH = "/api/settings/agents"


class AgentPeer:
    def __init__(self):
        self.requests = []
        self.fail = False
        self.response = {"ok": True}

    def complete(self, request):
        self.requests.append(request)
        if self.fail:
            raise RuntimeError("private-provider-secret")
        return LLMResponse(self.response, "local:codex", 20, 10, None)

    def close(self):
        pass

    def price(self, model):
        return None


@pytest.fixture
def agent_ui(harness, monkeypatch):
    peer = AgentPeer()
    items = (
        SimpleNamespace(
            id="codex", name="Codex", installed=True, supported=True, version="1.0", detail=None
        ),
        SimpleNamespace(
            id="claude",
            name="Claude",
            installed=False,
            supported=True,
            version=None,
            detail="尚未安装",
        ),
        SimpleNamespace(
            id="pi", name="Pi", installed=True, supported=False, version="1.0", detail="暂未接入"
        ),
        SimpleNamespace(
            id="qoder", name="Qoder", installed=True, supported=True, version="1.1.91", detail=None
        ),
    )
    monkeypatch.setattr(service_models, "discover_agents", lambda: items)
    monkeypatch.setattr(service_agents, "LocalAgentLLM", lambda *args: peer)
    monkeypatch.setattr(bootstrap, "LocalAgentLLM", lambda *args: peer)
    ui = connected(harness)
    ui.peer = peer
    yield ui
    ui.client.close()


@pytest.mark.parametrize("agent", ["codex", "qoder"])
def test_discovery_does_not_call_model_and_selection_persists_with_api_fallback(agent_ui, agent):
    ui = agent_ui
    assert ui.client.put("/api/settings/models", json=draft(tasks=["ask"])).is_success
    previous_route = ui.runtime.snapshot().llm.require_route("ask")
    before = load_config(ui.harness.root / "config").llm
    view = ui.client.get(PATH).json()
    assert view["selected"] is None and len(view["agents"]) == 4
    assert ui.peer.requests == []
    selected = ui.client.put(PATH, json={"selected": agent, "disabled": ["pi"]})
    assert selected.status_code == 200
    assert selected.json()["selected"] == agent
    config = load_config(ui.harness.root / "config")
    assert config.llm.local_agents.selected == agent
    assert config.llm.local_agents.disabled == ("pi",)
    assert config.llm.tasks == before.tasks
    assert config.llm.providers == before.providers
    assert ui.runtime.snapshot().llm.require_route("ask").llm is ui.peer
    rebuilt = bootstrap.build_llm(config, ui.harness.ctx.store, ui.harness.clock, ui.secrets)
    assert rebuilt.require_route("ask").llm is ui.peer
    result = ui.client.put(PATH, json={"selected": None, "disabled": [agent, "pi"]})
    assert result.status_code == 200
    restored_route = ui.runtime.snapshot().llm.require_route("ask")
    assert restored_route.model == previous_route.model
    assert restored_route.provider_version == previous_route.provider_version
    assert ui.peer.requests == []


@pytest.mark.parametrize(
    "selected,disabled",
    [
        ("claude", []),
        ("", []),
        ("pi", []),
        ("unknown", []),
        ("codex", ["codex"]),
        (None, ["other"]),
    ],
)
def test_unavailable_or_disabled_selection_is_rejected_without_config_write(
    agent_ui, selected, disabled
):
    ui = agent_ui
    path = ui.harness.root / "config" / "llm.yaml"
    before = path.read_bytes()
    response = ui.client.put(PATH, json={"selected": selected, "disabled": disabled})
    assert response.status_code == 422
    assert path.read_bytes() == before and not ui.peer.requests


@pytest.mark.parametrize("agent", ["codex", "qoder"])
def test_probe_is_explicit_does_not_activate_and_does_not_expose_cli_errors(agent_ui, agent):
    ui = agent_ui
    response = ui.client.post(PATH + "/test", json={"agent": agent})
    assert response.json() == {"ok": True, "code": None}
    assert ui.runtime.agents_view().selected is None
    assert len(ui.peer.requests) == 1
    assert ui.runtime.snapshot().store.runs.llm_call_count("configuration_test") == 1
    ui.peer.fail = True
    response = ui.client.post(PATH + "/test", json={"agent": agent})
    assert response.json() == {"ok": False, "code": "agent_test_failed"}
    assert "private" not in response.text
    ui.client.put(PATH, json={"selected": None, "disabled": [agent]})
    response = ui.client.post(PATH + "/test", json={"agent": agent})
    assert response.json()["code"] == "agent_disabled"
    assert len(ui.peer.requests) == 2


def test_probe_respects_unknown_price_token_limit(agent_ui):
    ui = agent_ui
    ctx = ui.runtime.snapshot()
    ui.runtime._ctx = replace(ctx, llm=replace(ctx.llm, daily_tokens_unpriced=0))
    response = ui.client.post(PATH + "/test", json={"agent": "codex"})
    assert response.json() == {"ok": False, "code": "budget_exceeded"}
    assert ui.peer.requests == []


def test_settings_mutations_require_csrf(agent_ui):
    ui = agent_ui
    del ui.client.headers["X-CSRF-Token"]
    assert ui.client.put(PATH, json={"selected": "codex"}).status_code == 403
    assert ui.client.post(PATH + "/test", json={"agent": "codex"}).status_code == 403
    assert not ui.peer.requests


@pytest.mark.parametrize("agent", ["codex", "qoder"])
def test_local_question_receives_real_paper_and_memory_and_verifies_citations(agent_ui, agent):
    ui = agent_ui
    a = _paper(ui.harness, "main")
    b = _paper(ui.harness, "memory", "A survival mechanism explains the treatment.")
    note = ui.harness.ctx.store.reader.add_annotation(
        NewAnnotation(b, "note", None, None, None, "My survival treatment observation."),
        ui.harness.ctx.now_iso(),
    )
    assert ui.client.put(PATH, json={"selected": agent, "disabled": []}).status_code == 200
    ui.peer.response = {
        "statements": [
            {
                "text": "This treatment improves survival.",
                "citations": [{"paper_id": a, "page": 1, "quote": MAIN}],
            }
        ]
    }
    response = ui.client.post(
        f"/api/qa/threads/{paper_thread(ui.runtime.snapshot(), a).id}/messages",
        json={
            "text": "Explain survival treatment",
            "request_id": "local-question",
        },
    )
    assert response.status_code == 202, response.text
    question_id = response.json()["question"]["id"]
    ctx = ui.runtime.snapshot()
    job = ctx.store.jobs.get(qa.question_job_key(question_id))
    qa.AskStage().process(ctx, job.payload)
    assert len(ui.peer.requests) == 1
    request = ui.peer.requests[0]
    assert MAIN in request.user and note.body in request.user
    assert a in request.user and b in request.user
    answer = ctx.store.qa.answer(question_id)
    assert answer.statements[0].citations[0].quote == MAIN
    assert answer.context["sources"]
    assert ctx.store.runs.llm_call_count("ask") == 1


def test_api_model_updates_preserve_agent_selection(agent_ui):
    ui = agent_ui
    assert ui.client.put(PATH, json={"selected": "codex", "disabled": []}).status_code == 200
    # 不发模型请求；只保存另一项任务的 API 配置。
    response = ui.client.put("/api/settings/models", json=draft(tasks=["translate"]))
    assert response.status_code == 200, response.text
    assert ui.runtime.agents_view().selected == "codex"
    assert ui.runtime.snapshot().llm.require_route("ask").llm is ui.peer
    status = next(row for row in response.json()["tasks"] if row["task"] == "ask")
    assert status["provider"] == "local_codex" and status["ready"]
    assert not ui.peer.requests


def test_agent_model_effort_and_qa_attachments_roundtrip(agent_ui):
    ui = agent_ui
    a = _paper(ui.harness, "main")
    saved = ui.client.put(
        PATH,
        json={
            "selected": "codex",
            "disabled": [],
            "model": "gpt-5.4",
            "reasoning_effort": "high",
        },
    )
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["selected"] == "codex"
    assert body["model"] == "gpt-5.4"
    assert body["reasoning_effort"] == "high"
    config = load_config(ui.harness.root / "config")
    assert config.llm.local_agents.model == "gpt-5.4"
    assert config.llm.local_agents.reasoning_effort == "high"
    assert ui.runtime.snapshot().llm.require_route("ask").model == "gpt-5.4"

    ui.peer.response = {
        "statements": [
            {
                "text": "The attached snippet and figure match the paper.",
                "citations": [{"paper_id": a, "page": 1, "quote": MAIN}],
            }
        ]
    }
    png_b64 = (
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJ"
        "AAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
    )
    thread_id = paper_thread(ui.runtime.snapshot(), a).id
    response = ui.client.post(
        f"/api/qa/threads/{thread_id}/messages",
        json={
            "text": "Compare attachment with paper",
            "request_id": "attach-question",
            "attachments": [
                {
                    "name": "preprocess.py",
                    "media_type": "text/x-python",
                    "kind": "text",
                    "content": "def extract_features(x): return x",
                },
                {
                    "name": "fig1.png",
                    "media_type": "image/png",
                    "kind": "image",
                    "content": png_b64,
                },
            ],
        },
    )
    assert response.status_code == 202, response.text
    view = response.json()
    assert len(view["question"]["attachments"]) == 2
    assert view["question"]["attachments"][0]["name"] == "preprocess.py"
    assert view["question"]["attachments"][1]["kind"] == "image"
    question_id = view["question"]["id"]
    ctx = ui.runtime.snapshot()
    job = ctx.store.jobs.get(qa.question_job_key(question_id))
    qa.AskStage().process(ctx, job.payload)
    assert len(ui.peer.requests) == 1
    req = ui.peer.requests[0]
    assert req.model == "gpt-5.4"
    assert "preprocess.py" in req.user and "def extract_features" in req.user
    assert len(req.images) == 1 and req.images[0].media_type == "image/png"
