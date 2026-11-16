"""问答提交、历史与批注。模型只由按需阶段调用。"""

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest
from fastapi.testclient import TestClient

from litgleaner.application import qa_threads
from litgleaner.ports.llm import LLMCall
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.e2e.conftest import Harness, paper


@pytest.fixture
def question_ui(harness: Harness):
    harness.write_papers([paper("Question Study", 5), paper("Another Study", 5)])
    assert harness.run().ok
    paper_id = harness.ctx.store.judgments.papers_with_scores()[0]
    harness.edit_yaml(
        "llm.yaml",
        lambda data: data["tasks"].update(
            ask={"provider": "main", "model": "cheap", "prompt": "ask"}
        ),
    )
    harness.rebuild()
    harness.llm.overrides["ask"] = {
        "statements": [
            {
                "text": "模型解释机制",
                "citations": [{"paper_id": paper_id, "page": 1, "quote": "We found it works."}],
            },
            {"text": "没有原文依据的推断", "citations": []},
        ]
    }
    client = TestClient(
        create_app(harness.ctx, LocalSecurity(48131, launch_token="qa-test"), None),
        base_url="http://127.0.0.1:48131",
    )
    client.get("/launch", params={"token": "qa-test"})
    csrf = {"X-CSRF-Token": client.get("/api/session").json()["csrf_token"]}
    thread = qa_threads.create(harness.ctx, "paper", paper_id)
    yield harness, thread.id, client, csrf
    client.close()


def _submit(client: TestClient, paper_id: str, headers: dict[str, str]):
    response = client.post(
        f"/api/qa/threads/{paper_id}/messages",
        json={"text": "方法为什么有效？", "request_id": "question-1"},
        headers=headers,
    )
    assert response.status_code == 202, response.text
    return response.json()


def test_question_lifecycle_is_queued_idempotent_and_retrievable(question_ui):
    harness, paper_id, client, csrf = question_ui
    created = _submit(client, paper_id, csrf)
    assert created["state"] == "queued" and created["answer"] is None
    again = _submit(client, paper_id, csrf)
    assert again["question"]["id"] == created["question"]["id"]
    assert harness.llm_calls("ask") == 0
    assert harness.run("ask").ok
    result = client.get(f"/api/qa/threads/{paper_id}/messages").json()
    assert len(result) == 1 and result[0]["state"] == "done"
    assert harness.llm_calls("ask") == 1
    statements = result[0]["answer"]["statements"]
    assert statements[0]["citations"][0]["quote"] == "We found it works."
    assert statements[1]["inference"] and statements[1]["citations"] == []
    assert "模型解释机制" in client.get("/api/search", params={"q": "解释机制"}).text


def test_question_and_answer_can_be_saved_as_annotation_with_provenance(question_ui):
    harness, paper_id, client, csrf = question_ui
    question_id = _submit(client, paper_id, csrf)["question"]["id"]
    path = f"/api/qa/questions/{question_id}/annotation"
    assert client.post(path, headers=csrf).status_code == 422
    assert harness.run("ask").ok
    response = client.post(path, headers=csrf)
    assert response.status_code == 201
    note = response.json()
    assert note["kind"] == "note" and note["page"] == 1
    assert note["body"] == "方法为什么有效？"
    assert note["quote"] == "We found it works."
    assert note["qa_question_id"] == question_id
    source = client.get(f"/api/qa/questions/{note['qa_question_id']}").json()
    assert source["answer"]["statements"][0]["text"] == "模型解释机制"
    hits = client.get("/api/search", params={"q": "模型解释机制"}).json()["hits"]
    assert hits and all(hit["authorship"] == "model" for hit in hits)


def test_qa_rejects_csrf_cross_paper_ids_and_conflicting_request_ids(question_ui):
    harness, paper_id, client, csrf = question_ui
    path = f"/api/qa/threads/{paper_id}/messages"
    body = {"text": "问题", "request_id": "question-1"}
    assert client.post(path, json=body).status_code == 403
    question_id = _submit(client, paper_id, csrf)["question"]["id"]
    assert client.post(path, json=body, headers=csrf).status_code == 422
    assert client.get("/api/qa/threads/missing/messages").status_code == 404
    assert client.get(f"/api/papers/{paper_id}/qa").status_code == 404
    assert client.get(f"/api/papers/{paper_id}/qa/{question_id}").status_code == 404
    assert harness.llm_calls("ask") == 0


def test_qa_budget_state_is_visible_while_question_stays_pending(question_ui):
    harness, paper_id, client, csrf = question_ui
    question_id = _submit(client, paper_id, csrf)["question"]["id"]
    # create_app 固定同一ctx；网关预算来自数据库，记一条真实结构的测试账单。
    harness.ctx.store.runs.record_llm_call(
        LLMCall("configuration_test", "test-model", "test", 1, 1, 10, True),
        harness.ctx.now_iso(),
    )
    response = client.get(f"/api/qa/questions/{question_id}")
    assert response.json()["state"] == response.json()["code"] == "budget_exceeded"
    assert harness.run("ask").budget_stopped
    assert harness.ctx.store.jobs.get(f"ask:{question_id}").status == "pending"
    assert harness.llm_calls("ask") == 0


def test_thread_create_rename_list_and_library_validation(question_ui):
    harness, _, client, csrf = question_ui
    body = {"scope": "library"}
    assert client.post("/api/qa/threads", json=body).status_code == 403
    created = client.post("/api/qa/threads", json=body, headers=csrf)
    assert created.status_code == 201
    thread_id = created.json()["id"]
    path = f"/api/qa/threads/{thread_id}"
    assert client.patch(path, json={"title": "Library topic"}).status_code == 403
    assert (
        client.patch(path, json={"title": "Library topic"}, headers=csrf).json()["title"]
        == "Library topic"
    )
    assert client.get("/api/qa/threads?scope=library").json()[0]["id"] == thread_id
    assert client.get("/api/qa/threads?scope=paper").status_code == 422
    assert (
        client.post(
            path + "/messages",
            json={"text": "question", "selection": "bad", "request_id": "r"},
            headers=csrf,
        ).status_code
        == 422
    )
    question = client.post(
        path + "/messages", json={"text": "library question", "request_id": "r"}, headers=csrf
    ).json()
    assert harness.run("ask").ok
    assert question["thread_id"] == thread_id
    assert client.get(path + "/messages").json()[0]["state"] == "done"


def test_sse_live_phase_draft_final_and_not_live(question_ui):

    harness, thread_id, client, csrf = question_ui
    question_id = _submit(client, thread_id, csrf)["question"]["id"]
    path = f"/api/qa/questions/{question_id}/events"
    ready = Event()

    def events():
        ready.set()
        return client.get(path).text

    with ThreadPoolExecutor() as executor:
        future = executor.submit(events)
        assert ready.wait(1)
        harness.ctx.qa_live.publish(question_id, "phase", "generating")
        harness.ctx.qa_live.publish(question_id, "draft", "unverified")
        harness.ctx.qa_live.publish(question_id, "final", question_id)
        text = future.result(timeout=3)
    harness.ctx.qa_live.finish(question_id)
    assert "event: phase" in text and "event: draft" in text and "event: final" in text
    assert "event: not_live" in client.get(path).text


def test_queued_task_sends_real_sse_and_then_verified_view(question_ui, monkeypatch):
    harness, thread_id, client, csrf = question_ui
    question_id = _submit(client, thread_id, csrf)["question"]["id"]
    generating, subscribed, release = Event(), Event(), Event()
    original_complete = type(harness.llm).complete
    original_subscribe = harness.ctx.qa_live.subscribe

    def complete(self, request):
        if request.task == "ask":
            generating.set()
            assert release.wait(5)
        return original_complete(self, request)

    def subscribe(id_):
        subscription = original_subscribe(id_)
        subscribed.set()
        return subscription

    monkeypatch.setattr(type(harness.llm), "complete", complete)
    monkeypatch.setattr(harness.ctx.qa_live, "subscribe", subscribe)
    with ThreadPoolExecutor() as executor:
        task = executor.submit(harness.run, "ask")
        assert generating.wait(5)
        events = executor.submit(client.get, f"/api/qa/questions/{question_id}/events")
        assert subscribed.wait(5)
        release.set()
        assert task.result(timeout=5).ok
        stream = events.result(timeout=5).text
    assert "event: phase" in stream and "generating" in stream and "verifying" in stream
    assert "event: draft" in stream and "event: final" in stream
    result = client.get(f"/api/qa/threads/{thread_id}/messages").json()[0]
    assert result["thread_id"] == thread_id and result["state"] == "done"
    assert result["answer"]["statements"][0]["citations"][0]["quote"] == "We found it works."
