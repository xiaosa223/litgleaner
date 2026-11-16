from litgleaner.application.documents import load_document
from tests.e2e.relate_helpers import HERE
from tests.e2e.test_qa_history_context import history_case

__all__ = ["history_case"]
import json

import pytest

from litgleaner.application import qa, qa_threads
from litgleaner.application.pipeline import run_on_demand
from litgleaner.domain.errors import InvalidRequest


def test_threads_isolate_history_and_request_identity(harness, history_case):
    first = qa_threads.create(harness.ctx, "paper", history_case)
    question = qa.queue(harness.ctx, first.id, "First topic", request_id="same")
    second = qa_threads.create(harness.ctx, "paper", history_case)
    assert run_on_demand(harness.ctx).ok
    other = qa.queue(harness.ctx, second.id, "Other topic", request_id="same")
    manifest = harness.ctx.store.jobs.get(qa.question_job_key(other.id)).payload["context"]
    assert "conversation_history" not in json.loads(manifest["inputs"])
    assert other.id != question.id
    harness.clock.advance(seconds=1)
    following = qa.queue(harness.ctx, first.id, "Follow up", request_id="next")
    data = harness.ctx.store.jobs.get(qa.question_job_key(following.id)).payload["context"]
    assert (
        json.loads(data["inputs"])["conversation_history"]["turns"][0]["question_id"] == question.id
    )
    threads = qa_threads.list_threads(harness.ctx, "paper", history_case)
    assert threads[0].title == "First topic"
    assert threads[0].last_question == "Follow up"


def test_library_context_uses_only_library_and_requires_covered_mentions(harness, history_case):

    state = harness.ctx.store.papers.get_fulltext(history_case)
    document = load_document(harness.ctx, state.doc_key)
    harness.ctx.store.search.replace_document(history_case, state.doc_key, document.blocks)
    thread = qa_threads.create(harness.ctx, "library", None)
    harness.llm.overrides["ask"] = {
        "statements": [
            {
                "text": "Supported library statement",
                "citations": [{"paper_id": history_case, "page": 2, "quote": HERE}],
                "mentioned_paper_ids": [history_case],
            }
        ]
    }
    question = qa.queue(harness.ctx, thread.id, "sparse sequence alignment", request_id="library")
    manifest = harness.ctx.store.jobs.get(qa.question_job_key(question.id)).payload["context"]
    assert json.loads(manifest["inputs"])["paper_id"] is None
    assert manifest["sources"]
    assert {
        s["paper_id"] for s in manifest["sources"]
    } <= harness.ctx.store.stale_snapshot().library_paper_ids
    assert run_on_demand(harness.ctx).ok
    answer = qa.answer(harness.ctx, question.id)
    assert answer.context == manifest
    assert answer.statements[0].citations[0].paper_id == history_case


def test_library_rejects_selection_and_thread_title_limits(harness, history_case):

    thread = qa_threads.create(harness.ctx, "library", None)
    with pytest.raises(InvalidRequest):
        qa.queue(harness.ctx, thread.id, "question", "selection", request_id="bad")
    for title in ("", " ", "a" * 61):
        with pytest.raises(InvalidRequest):
            qa_threads.rename(harness.ctx, thread.id, title)
