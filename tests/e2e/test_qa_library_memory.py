import json
from dataclasses import replace

from litgleaner.application import qa, qa_threads
from litgleaner.application.pipeline import run_on_demand
from tests.e2e.test_qa_memory_workflow import NOTE, memory_case

__all__ = ["memory_case"]


def _queue(harness, text):
    thread = qa_threads.create(harness.ctx, "library", None)
    question = qa.queue(harness.ctx, thread.id, text, request_id="library")
    manifest = harness.ctx.store.jobs.get(qa.question_job_key(question.id)).payload["context"]
    return question, manifest


def test_library_reuses_verified_relations_and_user_records(harness, memory_case):
    a, b, relation, note = memory_case
    question, manifest = _queue(harness, "Compare sparse sequence attention alignment experiments")
    assert {r["id"] for r in manifest["relations"]} == {relation.id}
    assert any(s["source_id"] == note.id for s in manifest["sources"])
    assert {a, b} <= set(manifest["papers"])
    assert json.loads(manifest["inputs"])["paper_id"] is None
    harness.llm.overrides["ask"] = {
        "statements": [
            {
                "text": f"User evidence for [[paper:{b}]]",
                "citations": [],
                "note_citations": [
                    {"paper_id": b, "source_id": note.id, "kind": "note", "quote": NOTE}
                ],
                "mentioned_paper_ids": [b],
            }
        ]
    }
    assert run_on_demand(harness.ctx).ok
    statement = qa.answer(harness.ctx, question.id).statements[0]
    assert statement.note_citations[0].source_id == note.id and not statement.inference


def test_library_does_not_spend_context_on_unrelated_relations(harness, memory_case):
    _, manifest = _queue(harness, "mitochondrial photosynthesis chloroplast")
    assert manifest["relations"] == []


def test_library_frozen_membership_is_rechecked_before_spending(harness, memory_case, monkeypatch):
    _, b, _, _ = memory_case
    question, manifest = _queue(harness, "Compare sparse sequence attention alignment experiments")
    original = harness.ctx.store.stale_snapshot

    def snapshot():
        data = original()
        return replace(data, library_paper_ids=data.library_paper_ids - {b})

    monkeypatch.setattr(harness.ctx.store, "stale_snapshot", snapshot)
    assert not run_on_demand(harness.ctx).ok
    assert qa.answer(harness.ctx, question.id) is None and harness.llm_calls("ask") == 0
    assert manifest["sources"]
