from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

from litgleaner.application import qa_threads
from litgleaner.domain.qa import Question
from tests.e2e.test_qa_history_context import history_case
from tests.e2e.test_qa_server import question_ui

__all__ = ["history_case", "question_ui"]


def test_create_reuses_empty_thread_only_in_same_scope(harness, history_case):
    first = qa_threads.create(harness.ctx, "paper", history_case)
    assert qa_threads.create(harness.ctx, "paper", history_case).id == first.id
    library = qa_threads.create(harness.ctx, "library", None)
    assert library.id != first.id
    assert qa_threads.create(harness.ctx, "library", None).id == library.id


def test_create_reuses_empty_thread_outside_list_limit(harness):
    empty = qa_threads.create(harness.ctx, "library", None)
    for index in range(205):
        item = replace(empty, id=f"extra-{index:04d}", updated_at="z")
        harness.ctx.store.qa.add_thread(item)
        harness.ctx.store.qa.add_question(
            Question(
                f"q-{index}", None, f"r-{index}", "Occupied", None, None, "zh-CN", "z", item.id
            )
        )
    assert qa_threads.create(harness.ctx, "library", None).id == empty.id


def test_concurrent_create_reuses_single_empty_thread(harness):
    def create(_):
        return qa_threads.create(harness.ctx, "library", None).id

    with ThreadPoolExecutor(max_workers=4) as pool:
        ids = tuple(pool.map(create, range(12)))
    assert len(set(ids)) == 1
    assert len(harness.ctx.store.qa.threads("library")) == 1


def test_post_thread_reuses_empty_after_submission_failure(question_ui):
    harness, _, client, csrf = question_ui
    harness.ctx.llm.routes.pop("ask")
    first = client.post("/api/qa/threads", json={"scope": "library"}, headers=csrf)
    assert first.status_code == 201
    thread_id = first.json()["id"]
    failed = client.post(
        f"/api/qa/threads/{thread_id}/messages",
        json={"text": "Question", "request_id": "failed"},
        headers=csrf,
    )
    assert failed.status_code == 409
    again = client.post("/api/qa/threads", json={"scope": "library"}, headers=csrf)
    assert again.status_code == 201
    assert again.json()["id"] == thread_id
    assert len(client.get("/api/qa/threads?scope=library").json()) == 1
