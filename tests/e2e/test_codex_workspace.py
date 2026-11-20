import base64
import json
import re
import time
import tomllib
from contextlib import contextmanager
from pathlib import Path

from fastapi.testclient import TestClient

from litgleaner.adapters.llm import codex_session
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.e2e.conftest import paper
from tests.helpers.pdf import make_pdf


class Peer:
    def __init__(self):
        self.calls = []
        self.sent = []
        self.events = []
        self.release = False

    def call(self, method, params, deadline):
        self.calls.append((method, params))
        if method == "model/list":
            return {
                "data": [
                    {
                        "model": "actual-model",
                        "displayName": "Actual model",
                        "isDefault": True,
                        "defaultReasoningEffort": "medium",
                        "inputModalities": ["text", "image"],
                        "supportedReasoningEfforts": [{"reasoningEffort": "medium"}],
                    }
                ]
            }
        if method in {"thread/start", "thread/resume"}:
            return {
                "thread": {"id": "native-thread"},
                "approvalPolicy": params["approvalPolicy"],
                "activePermissionProfile": {"id": params["permissions"]},
                "runtimeWorkspaceRoots": params["runtimeWorkspaceRoots"],
            }
        if method == "mcpServerStatus/list":
            return {
                "data": [{"name": "litgleaner", "tools": {"read_paper": {}, "search_library": {}}}]
            }
        if method == "thread/turns/list":
            return {"data": [{"items": [{"type": "agentMessage", "id": "old", "text": "历史"}]}]}
        assert method == "turn/start"
        assert "outputSchema" not in params
        assert re.fullmatch(
            r"[a-z][a-z0-9_]{0,63}", params["additionalContext"]["litgleaner"]["name"]
        )
        details = {"threadId": params["threadId"], "turnId": "native-turn"}
        self.events = [
            {
                "method": "item/agentMessage/delta",
                "params": {
                    **details,
                    "itemId": "answer",
                    "delta": "原生草稿",
                },
            },
            {
                "method": "item/commandExecution/requestApproval",
                "id": 100,
                "params": {**details, "command": "request outside access"},
            },
        ]
        return {"turn": {"id": "native-turn"}}

    def next_message(self, deadline):
        until = min(deadline, time.monotonic() + 3)
        while not self.events and time.monotonic() < until:
            if self.release:
                return {
                    "method": "turn/completed",
                    "params": {
                        "threadId": "native-thread",
                        "turn": {"id": "native-turn", "status": "interrupted"},
                    },
                }
            time.sleep(0.01)
        assert self.events
        return self.events.pop(0)

    def send(self, message):
        self.sent.append(message)
        if message.get("method") in {"turn/steer", "turn/interrupt"}:
            self.events.append({"id": message["id"], "result": {}})
            if message["method"] == "turn/interrupt":
                self.release = True


def _eventually(callback):
    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        if result := callback():
            return result
        time.sleep(0.02)
    raise AssertionError("Codex 原生事件未到达浏览器接口")


def _client(harness, directory):
    app = create_app(harness.ctx, LocalSecurity(48291, "test"), None, agent_directory=directory)
    client = TestClient(app, base_url="http://127.0.0.1:48291")
    client.get("/launch?token=test")
    client.headers["X-CSRF-Token"] = client.get("/api/session").json()["csrf_token"]
    return app, client


def test_paper_turn_controls_native_session_and_restores_history(harness, tmp_path, monkeypatch):
    peer = Peer()

    @contextmanager
    def connect(*args):
        yield peer

    monkeypatch.setattr(codex_session, "connect", connect)
    monkeypatch.setattr("litgleaner.server.codex_workspace._agent_executable", lambda _: "codex")
    harness.write_papers([paper("Workspace Paper", 5)])
    harness.run()
    directory = tmp_path / "workspaces"
    _, client = _client(harness, directory)
    paper_id = client.get("/api/inbox").json()["recommended"][0]["paper_id"]
    assert client.get("/api/agent/models").json()[0]["efforts"] == ["medium"]
    session_id = client.post("/api/agent/sessions").json()["id"]
    path = f"/api/agent/sessions/{session_id}"
    pdf = make_pdf([["Attachment text for the native tool"]])
    png = b"\x89PNG\r\n\x1a\n"
    payload = {
        "session_id": session_id,
        "text": "Inspect these",
        "paper_id": paper_id,
        "selection": "chosen material",
        "page": 8,
        "model": "actual-model",
        "effort": "medium",
        "attachments": [
            {
                "name": "../../sample.pdf",
                "suffix": "pdf",
                "content": base64.b64encode(pdf).decode(),
            },
            {"name": "plot.png", "suffix": "png", "content": base64.b64encode(png).decode()},
        ],
    }
    assert client.post("/api/agent/turn", json={**payload, "effort": "xhigh"}).status_code == 422
    assert client.post("/api/agent/turn", json=payload).status_code == 202

    def approval():
        state = client.get(path).json()
        return state if state["approvals"] else None

    state = _eventually(approval)
    assert state["items"][0]["text"] == "原生草稿"
    assert state["approvals"][0]["allow"] is False
    assert client.post("/api/agent/turn", json=payload).status_code == 409
    assert client.post(f"{path}/approvals/100", json={"accept": True}).status_code == 422
    assert client.post(f"{path}/approvals/100", json={"accept": False}).status_code == 204
    assert client.post(f"{path}/steer", json={"text": "Consider the result"}).status_code == 204
    assert client.post(f"{path}/stop").status_code == 204
    _eventually(lambda: client.get(path).json()["status"] == "interrupted")
    assert peer.sent[0] == {"id": 100, "result": {"decision": "decline"}}
    assert peer.sent[1]["params"]["expectedTurnId"] == "native-turn"
    turn = next(params for method, params in peer.calls if method == "turn/start")
    context = json.loads(turn["additionalContext"]["litgleaner"]["value"])
    assert context["paper_id"] == paper_id and context["page"] == 9
    assert context["selection"] == "chosen material" and context["scope"] == "paper"
    assert turn["model"] == "actual-model" and turn["effort"] == "medium"
    image = Path(turn["input"][1]["path"])
    assert image.read_bytes() == png
    assert (image.parent / "file-1.pdf").read_bytes() == pdf
    assert "extracted_pdf_text" in turn["input"][0]["text"]
    assert (image.parent / "file-1.pdf.txt").read_text() == "Attachment text for the native tool"
    assert image.is_relative_to(directory / session_id / "workspace")
    assert not (tmp_path / "sample.pdf").exists()

    _, restarted = _client(harness, directory)
    assert restarted.get(path).json()["items"][0]["text"] == "历史"
    assert restarted.post("/api/agent/turn", json=payload).status_code == 202
    _eventually(lambda: any(method == "thread/resume" for method, _ in peer.calls))
    peer.release = True
    _eventually(lambda: restarted.get(path).json()["status"] == "interrupted")


def test_knowledge_mcp_requires_bearer_and_preserves_provenance(harness, tmp_path):
    harness.write_papers([paper("Workspace Source", 5)])
    harness.run()
    app, client = _client(harness, tmp_path / "workspaces")
    paper_id = client.get("/api/inbox").json()["recommended"][0]["paper_id"]
    endpoint = "/api/agent/knowledge"
    request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
    assert client.post(endpoint, json=request).status_code == 401
    auth = {"Authorization": f"Bearer {app.state.codex_workspace.token}"}
    assert (
        client.post(
            endpoint, json=request, headers={**auth, "Origin": "https://foreign.test"}
        ).status_code
        == 403
    )
    assert {
        tool["name"]
        for tool in client.post(endpoint, json=request, headers=auth).json()["result"]["tools"]
    } == {
        "read_paper",
        "search_library",
    }
    request.update(
        method="tools/call", params={"name": "read_paper", "arguments": {"paper_id": paper_id}}
    )
    result = client.post(endpoint, json=request, headers=auth).json()["result"]
    assert json.loads(result["content"][0]["text"])["title"] == "Workspace Source"
    request["params"] = {"name": "search_library", "arguments": {"query": "Workspace Source"}}
    result = client.post(endpoint, json=request, headers=auth).json()["result"]
    assert any(
        item["paper_id"] == paper_id and item["authorship"] == "author"
        for item in json.loads(result["content"][0]["text"])
    )


def test_native_launch_keeps_code_mode_and_disables_other_mcp(tmp_path, monkeypatch):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    (tmp_path / "config.toml").write_text(
        '[mcp_servers.remote]\nurl = "https://example.test"\n'
        '[mcp_servers.local]\ncommand = "user-tool"\n',
        encoding="utf-8",
    )
    argv = codex_session.session_args("/codex", "http://127.0.0.1:48291/api/agent/knowledge")
    configs = [argv[i + 1] for i, arg in enumerate(argv) if arg == "-c"]
    assert "features.code_mode_host=true" in configs
    assert "features.code_mode_host=false" not in configs
    servers = tomllib.loads(next(line for line in configs if line.startswith("mcp_servers=")))
    servers = servers["mcp_servers"]
    assert servers["litgleaner"]["required"]
    assert servers["remote"]["enabled"] is False and servers["local"]["enabled"] is False
