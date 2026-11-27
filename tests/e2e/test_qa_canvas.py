import json
from dataclasses import replace

import pytest

from litgleaner.application import qa, qa_memory_run, qa_memory_state, qa_threads
from litgleaner.application.llm_gateway import Prompt, TaskRoute
from litgleaner.application.pipeline import run_on_demand
from litgleaner.application.stale_inputs import StaleInputs
from litgleaner.application.stale_language import check_answers
from litgleaner.domain.errors import PermanentError
from litgleaner.domain.guidance import AnswerCard, Guide, GuideQuestion, Sourced
from litgleaner.domain.hashing import stable_hash
from tests.e2e import canvas_http_helpers as helpers
from tests.e2e.memory_helpers import add
from tests.e2e.qa_memory_evidence_helpers import _note
from tests.e2e.relate_helpers import HERE, THERE, source

canvas_ui = helpers.canvas_ui
desk = helpers.desk

NOTE = "My sparse alignment conclusion needs a controlled baseline."
CHANGE = "A dense alignment counterexample would change my mind."
REASON = "The sparse alignment protocol supports this conclusion."


@pytest.fixture(autouse=True)
def ask_route(harness):
    route = TaskRoute(
        harness.llm,
        "strong",
        Prompt("ask", (harness.root / "prompts/ask.md").read_text()),
        "test-provider",
    )
    harness.ctx = replace(
        harness.ctx, llm=replace(harness.ctx.llm, routes={**harness.ctx.llm.routes, "ask": route})
    )


@pytest.fixture
def canvas_case(harness, desk):
    inside = add(harness, "canvas-inside", library=False)
    outside = add(harness, "canvas-outside")
    source(harness, inside, HERE)
    source(harness, outside, THERE)
    _note(harness, outside, "My sparse alignment memory must not escape the library.")
    base = helpers.new_canvas(desk)
    paper = helpers.add_node(desk, base, "paper", paper_id=inside)
    note = helpers.add_node(desk, base, text=NOTE)
    assert desk.patch(f"/api/canvas-nodes/{note}", json={"change_mind": CHANGE}).status_code == 200
    edge = helpers.add_edge(desk, base, paper, note)
    assert desk.patch(f"/api/canvas-edges/{edge}", json={"reason": REASON}).status_code == 200
    harness.llm.overrides["ask"] = {
        "statements": [
            {
                "text": "The canvas paper supplies the original evidence.",
                "citations": [{"paper_id": inside, "page": 2, "quote": HERE}],
                "mentioned_paper_ids": [inside],
            }
        ]
    }
    return {
        "base": base,
        "id": base.rsplit("/", 1)[1],
        "inside": inside,
        "outside": outside,
        "paper": paper,
        "note": note,
        "edge": edge,
    }


def _queue(harness, case):
    thread = qa_threads.create(harness.ctx, "canvas", canvas_id=case["id"])
    return qa.queue(harness.ctx, thread.id, "Explain sparse alignment", request_id="canvas-qa")


def _manifest(harness, question):
    return harness.ctx.store.jobs.get(qa.question_job_key(question.id)).payload["context"]


def _change(desk, case, change):
    if change == "text":
        response = desk.patch(f"/api/canvas-nodes/{case['note']}", json={"text": "Changed view"})
    elif change == "change_mind":
        response = desk.patch(
            f"/api/canvas-nodes/{case['note']}", json={"change_mind": "Different counterexample"}
        )
    elif change == "reason":
        response = desk.patch(
            f"/api/canvas-edges/{case['edge']}", json={"reason": "Different supporting reason"}
        )
    elif change == "node_delete":
        response = desk.delete(f"/api/canvas-nodes/{case['note']}")
    elif change == "edge_delete":
        response = desk.delete(f"/api/canvas-edges/{case['edge']}")
    else:
        assert change == "parent_delete"
        response = desk.delete(case["base"])
    assert response.status_code in {200, 204}, response.text


def test_canvas_thread_http_scope_and_question_identity_roundtrip(harness, desk, canvas_case):
    case = canvas_case
    body = {"scope": "canvas", "canvas_id": case["id"]}
    response = desk.post("/api/qa/threads", json=body)
    assert response.status_code == 201, response.text
    thread = response.json()
    assert thread["scope"] == "canvas" and thread["canvas_id"] == case["id"]
    assert thread["paper_id"] is None
    assert desk.get("/api/qa/threads", params=body).json() == [thread]
    assert desk.post("/api/qa/threads", json=body).json()["id"] == thread["id"]
    other = helpers.new_canvas(desk).rsplit("/", 1)[1]
    assert desk.get("/api/qa/threads", params={**body, "canvas_id": other}).json() == []
    response = desk.post(
        f"/api/qa/threads/{thread['id']}/messages",
        json={"text": "Explain sparse alignment", "request_id": "canvas-http"},
    )
    assert response.status_code == 202, response.text
    question = response.json()["question"]
    assert question["canvas_id"] == case["id"] and question["paper_id"] is None
    assert harness.ctx.store.qa.question(question["id"]).canvas_id == case["id"]
    assert desk.get(f"/api/qa/questions/{question['id']}").json()["question"] == question
    assert desk.get(f"/api/qa/threads/{thread['id']}/messages").json()[0]["question"] == question


@pytest.mark.parametrize("deleted", [False, True])
def test_canvas_thread_get_and_post_require_live_parent(desk, deleted):
    canvas_id = "missing"
    if deleted:
        base = helpers.new_canvas(desk)
        canvas_id = base.rsplit("/", 1)[1]
        assert desk.delete(base).status_code == 204
    body = {"scope": "canvas", "canvas_id": canvas_id}
    assert desk.get("/api/qa/threads", params=body).status_code == 404
    assert desk.post("/api/qa/threads", json=body).status_code == 404


@pytest.mark.parametrize(
    "body",
    [
        {"scope": "canvas"},
        {"scope": "canvas", "canvas_id": "missing", "paper_id": "missing"},
        {"scope": "library", "canvas_id": "missing"},
        {"scope": "paper", "paper_id": "missing", "canvas_id": "missing"},
    ],
)
def test_canvas_thread_rejects_ambiguous_scope_http(desk, body):
    assert desk.get("/api/qa/threads", params=body).status_code == 422
    assert desk.post("/api/qa/threads", json=body).status_code == 422


@pytest.mark.parametrize("scope", ["canvas", "library"])
@pytest.mark.parametrize(
    "extra", [{"selection": HERE}, {"page": 0}, {"selection": HERE, "page": 2}]
)
def test_nonpaper_questions_reject_selection_and_page(harness, desk, scope, extra):
    canvas_id = helpers.new_canvas(desk).rsplit("/", 1)[1] if scope == "canvas" else None
    thread = qa_threads.create(harness.ctx, scope, canvas_id=canvas_id)
    response = desk.post(
        f"/api/qa/threads/{thread.id}/messages",
        json={"text": "Question", "request_id": "bad-selection", **extra},
    )
    assert response.status_code == 422, response.text
    assert harness.ctx.store.qa.thread_questions(thread.id, 50) == ()
    assert harness.llm_calls("ask") == 0


def test_canvas_freezes_user_context_and_retrieves_only_real_canvas_papers(harness, canvas_case):
    case = canvas_case
    question = _queue(harness, case)
    manifest = _manifest(harness, question)
    data = json.loads(manifest["inputs"])
    assert (
        manifest["canvas"]
        == data["canvas"]
        == {"id": case["id"], "question": "What explains the result?"}
    )
    notes = manifest["canvas_notes"]
    assert isinstance(notes, list) and notes == data["canvas_notes"]
    assert {row["id"] for row in notes} == {"node:" + case["note"], "edge:" + case["edge"]}
    assert all(row["authorship"] == "user" and row["label"] == "[你写的]" for row in notes)
    assert all(row["canvas_id"] == case["id"] and row["version"] for row in notes)
    assert any(NOTE in row["text"] and CHANGE in row["text"] for row in notes)
    assert any(row["text"] == REASON for row in notes)
    assert case["inside"] not in harness.ctx.store.stale_snapshot().library_paper_ids
    assert manifest["sources"]
    assert {row["paper_id"] for row in manifest["sources"]} == {case["inside"]}
    assert any(row["kind"] == "author" for row in manifest["sources"])
    assert case["outside"] not in manifest["papers"]
    assert harness.llm_calls("ask") == 0
    assert run_on_demand(harness.ctx).ok
    answer = qa.answer(harness.ctx, question.id)
    assert answer.context == manifest
    assert answer.statements[0].citations[0].paper_id == case["inside"]
    assert (
        check_answers(StaleInputs(harness.ctx, harness.ctx.store.stale_snapshot()))[0].status
        == "current"
    )


@pytest.mark.parametrize("phase", ["before", "during", "saved", "final_lock"])
@pytest.mark.parametrize(
    "change", ["text", "change_mind", "reason", "node_delete", "edge_delete", "parent_delete"]
)
def test_frozen_canvas_changes_invalidate_each_execution_boundary(
    harness, desk, canvas_case, monkeypatch, *, phase, change
):
    question = _queue(harness, canvas_case)
    payload = harness.ctx.store.jobs.get(qa.question_job_key(question.id)).payload
    if phase == "saved":
        assert run_on_demand(harness.ctx).ok
        _change(desk, canvas_case, change)
        result = check_answers(StaleInputs(harness.ctx, harness.ctx.store.stale_snapshot()))[0]
        assert result.status == "stale" and result.reasons
        assert qa.answer(harness.ctx, question.id) is not None
        assert harness.llm_calls("ask") == 1
        return
    if phase == "before":
        _change(desk, canvas_case, change)
    elif phase == "during":
        original = type(harness.llm).complete

        def mutate_during(self, request):
            result = original(self, request)
            if request.task == "ask":
                _change(desk, canvas_case, change)
            return result

        monkeypatch.setattr(type(harness.llm), "complete", mutate_during)
    else:
        original_token = qa_memory_run.state_token
        checked = []

        def mutate_after_check(basis, manifest):
            token = original_token(basis, manifest)
            if not checked:
                _change(desk, canvas_case, change)
            checked.append(True)
            return token

        monkeypatch.setattr(qa_memory_run, "state_token", mutate_after_check)
    with pytest.raises(PermanentError, match="重新提问"):
        qa.AskStage().process(harness.ctx, payload)
    assert qa.answer(harness.ctx, question.id) is None
    assert harness.llm_calls("ask") == (0 if phase == "before" else 1)
    if phase == "final_lock":
        assert len(checked) == 2


def test_new_canvas_notes_do_not_expand_old_manifest_or_final_state(harness, desk, canvas_case):
    question = _queue(harness, canvas_case)
    manifest = _manifest(harness, question)
    basis = StaleInputs(harness.ctx, harness.ctx.store.stale_snapshot())
    token = qa_memory_state.state_token(basis, manifest)
    late = "An unrelated new sparse alignment conclusion."
    helpers.add_node(desk, canvas_case["base"], text=late)
    basis = StaleInputs(harness.ctx, harness.ctx.store.stale_snapshot())
    assert qa_memory_state.check(basis, question, manifest) == ((), ())
    assert qa_memory_state.state_token(basis, manifest) == token
    assert run_on_demand(harness.ctx).ok
    call = next(call for call in harness.llm.calls if call.task == "ask")
    assert manifest["inputs"] in call.user and late not in call.user
    assert qa.answer(harness.ctx, question.id).context == manifest
    assert (
        check_answers(StaleInputs(harness.ctx, harness.ctx.store.stale_snapshot()))[0].status
        == "current"
    )


@pytest.mark.parametrize("field", ["canvas", "canvas_notes"])
def test_actual_canvas_message_cannot_diverge_from_frozen_manifest(harness, canvas_case, field):
    question = _queue(harness, canvas_case)
    payload = harness.ctx.store.jobs.get(qa.question_job_key(question.id)).payload
    manifest = dict(payload["context"])
    data = json.loads(manifest["inputs"])
    data[field] = [] if field == "canvas_notes" else {"id": "different", "question": "Forged"}
    manifest["inputs"] = json.dumps(data)
    with pytest.raises(PermanentError, match="重新提问"):
        qa.AskStage().process(harness.ctx, {**payload, "context": manifest})
    assert harness.llm_calls("ask") == 0
    assert qa.answer(harness.ctx, question.id) is None


def _card(harness, paper_id, *, card_id="canvas-answer-card", text="My sparse alignment answer"):
    guide = Guide(
        id="canvas-guide",
        paper_id=paper_id,
        fingerprint="canvas-fingerprint",
        producer_version="test-guide",
        reading_language="zh-CN",
        created_at="t",
        model="offline",
        knowledge_empty=True,
        overview=Sourced(text="Overview"),
        concepts=(),
        questions=tuple(
            GuideQuestion(index=index, kind=kind, text="Explain alignment")
            for index, kind in enumerate(("understand", "compare", "transfer"))
        ),
    )
    guide = harness.ctx.store.learning.add_guide(guide)
    return harness.ctx.store.learning.add_card(
        AnswerCard(
            id=card_id,
            paper_id=paper_id,
            explanation_id=guide.id,
            question_index=0,
            revision=1,
            text=text,
            created_at=harness.ctx.now_iso(),
        )
    )


def test_answer_card_is_normative_user_note_without_invented_page(harness, canvas_case):
    case = canvas_case
    card = _card(harness, case["inside"])
    hits = harness.ctx.store.search.qa_hits("sparse alignment", (case["inside"],), limit=64)
    hit = next(hit for hit in hits if hit.kind == "answer_card")
    assert hit.id == card.id and hit.paper_id == card.paper_id
    assert hit.authorship == "user" and hit.page is None
    question = _queue(harness, case)
    manifest = _manifest(harness, question)
    sources = [row for row in manifest["sources"] if row["source_id"] == "answer_card:" + card.id]
    assert len(sources) == 1
    record = sources[0]
    assert record["paper_id"] == card.paper_id and record["kind"] == "note"
    assert record["text"] == card.text and record["page"] is None
    assert record["version"] == stable_hash(card.model_dump(mode="json"))
    harness.llm.overrides["ask"] = {
        "statements": [
            {
                "text": "This is the user's own alignment judgment, not an author quotation.",
                "citations": [],
                "note_citations": [
                    {
                        "paper_id": card.paper_id,
                        "source_id": "answer_card:" + card.id,
                        "kind": "note",
                        "quote": card.text,
                    }
                ],
                "mentioned_paper_ids": [card.paper_id],
            }
        ]
    }
    assert run_on_demand(harness.ctx).ok
    statement = qa.answer(harness.ctx, question.id).statements[0]
    assert not statement.citations
    assert statement.note_citations[0].source_id == "answer_card:" + card.id
    assert statement.note_citations[0].paper_id == card.paper_id
    assert (
        check_answers(StaleInputs(harness.ctx, harness.ctx.store.stale_snapshot()))[0].status
        == "current"
    )
    token = qa_memory_state.state_token(
        StaleInputs(harness.ctx, harness.ctx.store.stale_snapshot()), manifest
    )
    _card(harness, card.paper_id, card_id="later-card", text="My changed sparse alignment answer")
    basis = StaleInputs(harness.ctx, harness.ctx.store.stale_snapshot())
    assert qa_memory_state.check(basis, question, manifest) == ((), ())
    assert qa_memory_state.state_token(basis, manifest) == token


@pytest.mark.parametrize("spoof", ["text", "id", "paper_id", "authorship"])
def test_answer_card_fts_spoof_cannot_become_normative_qa_evidence(
    harness, canvas_case, monkeypatch, spoof
):
    case = canvas_case
    card = _card(harness, case["inside"])
    hits = harness.ctx.store.search.qa_hits("sparse alignment", (card.paper_id,), limit=64)
    original = next(hit for hit in hits if hit.kind == "answer_card")
    replacements = {
        "text": "Forged sparse alignment answer",
        "id": "missing-card",
        "paper_id": case["outside"],
        "authorship": "author",
    }
    forged = replace(original, **{spoof: replacements[spoof]})
    monkeypatch.setattr(harness.ctx.store.search, "qa_hits", lambda *_args, **_kwargs: (forged,))
    question = _queue(harness, case)
    manifest = _manifest(harness, question)
    assert not any(
        (row["source_id"] or "").startswith("answer_card:") for row in manifest["sources"]
    )
    assert "Forged sparse alignment answer" not in manifest["inputs"]
    assert run_on_demand(harness.ctx).ok
    assert harness.llm_calls("ask") == 1
