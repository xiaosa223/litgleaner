import json
from dataclasses import asdict, replace

import pytest
from sqlalchemy import update

from litgleaner.application import qa, qa_memory_run, qa_memory_state, qa_threads
from litgleaner.application.pipeline import run_on_demand
from litgleaner.application.stale_inputs import StaleInputs
from litgleaner.application.stale_language import check_answers
from litgleaner.domain.document import Block
from litgleaner.domain.errors import PermanentError
from litgleaner.domain.hashing import stable_hash
from litgleaner.infra.db.schema import paper
from tests.e2e import canvas_http_helpers as helpers
from tests.e2e import test_qa_canvas as canvas_qa
from tests.e2e.relate_helpers import source

canvas_ui = helpers.canvas_ui
desk = helpers.desk
ask_route = canvas_qa.ask_route

FIRST = "The selected sparse alignment protocol uses a controlled baseline."
SECOND = "The selected observation rules out unstable dense alternatives."
QUOTE = FIRST + "\n" + SECOND
ABSTRACT_LABEL = "[作者原文] 摘要，无 PDF 页码，不作为页级引文"


@pytest.fixture
def excerpt_case(harness, desk, request):
    kind = request.param
    item = helpers.seed_paper(harness, "excerpt-paper")
    if kind == "fulltext":
        source(harness, item.id, FIRST, blocks=(Block("text", FIRST, 2), Block("text", SECOND, 2)))
    base = helpers.new_canvas(desk)
    helpers.add_node(desk, base, "paper", paper_id=item.id)
    quote = QUOTE if kind == "fulltext" else item.abstract
    node = helpers.add_node(
        desk,
        base,
        "excerpt",
        paper_id=item.id,
        quote=quote,
        excerpt_source=kind,
        **({"page": 2} if kind == "fulltext" else {}),
    )
    harness.llm.overrides["ask"] = {
        "statements": [
            {
                "text": "The selected passage provides the context.",
                "citations": [{"paper_id": item.id, "page": 2, "quote": QUOTE}]
                if kind == "fulltext"
                else [],
            }
        ]
    }
    return {
        "base": base,
        "id": base.rsplit("/", 1)[1],
        "paper": item.id,
        "node": node,
        "quote": quote,
        "kind": kind,
    }


def _queue(harness, case):
    thread = qa_threads.create(harness.ctx, "canvas", canvas_id=case["id"])
    question = qa.queue(harness.ctx, thread.id, "Explain sparse alignment", request_id="excerpt-qa")
    payload = harness.ctx.store.jobs.get(qa.question_job_key(question.id)).payload
    return question, payload


def _basis(harness):
    return StaleInputs(harness.ctx, harness.ctx.store.stale_snapshot())


def _mutate(harness, desk, case, change):
    if change == "remove":
        assert desk.delete(f"/api/canvas-nodes/{case['node']}").status_code == 200
    elif change == "edit":
        repo = harness.ctx.store.canvases
        node = next(node for node in repo.nodes(case["id"]) if node.id == case["node"])
        quote = FIRST if case["kind"] == "fulltext" else "compares two measurement techniques."
        repo.save_node(replace(node, quote=quote))
    elif case["kind"] == "abstract":
        assert change == "original"
        harness.ctx.store._db.write(
            update(paper)
            .where(paper.c.id == case["paper"])
            .values(abstract=case["quote"] + " A new abstract conclusion.")
        )
    else:
        assert change == "original"
        source(harness, case["paper"], "The original evidence has been replaced.")


@pytest.mark.parametrize("excerpt_case", ["fulltext"], indirect=True)
def test_cross_block_excerpt_is_exact_priority_source_and_verified_page_citation(
    harness, excerpt_case
):
    case = excerpt_case
    question, payload = _queue(harness, case)
    manifest = payload["context"]
    selected = manifest["sources"][0]
    assert selected["id"] == "canvas_excerpt:" + case["node"]
    assert selected["paper_id"] == case["paper"] and selected["kind"] == "author"
    assert selected["text"] == QUOTE and selected["page"] == 2
    assert selected["doc_key"] == harness.ctx.store.papers.get_fulltext(case["paper"]).doc_key
    assert selected in json.loads(manifest["inputs"])["sources"]
    assert manifest["canvas_excerpts"] == []
    assert qa_memory_state.check(_basis(harness), question, manifest) == ((), ())
    assert run_on_demand(harness.ctx).ok
    citation = qa.answer(harness.ctx, question.id).statements[0].citations[0]
    assert (citation.paper_id, citation.page, citation.quote) == (case["paper"], 2, QUOTE)
    assert check_answers(_basis(harness))[0].status == "current"


@pytest.mark.parametrize("excerpt_case", ["abstract"], indirect=True)
def test_abstract_only_excerpt_is_context_not_fabricated_page_evidence(harness, excerpt_case):
    case = excerpt_case
    question, payload = _queue(harness, case)
    manifest = payload["context"]
    node = next(node for node in _basis(harness).snapshot.canvas_nodes if node.id == case["node"])
    expected = {
        "id": node.id,
        "paper_id": case["paper"],
        "quote": case["quote"],
        "source": "abstract",
        "label": ABSTRACT_LABEL,
        "version": stable_hash({"node": asdict(node), "abstract": case["quote"]}),
    }
    assert harness.ctx.store.papers.get_fulltext(case["paper"]) is None
    assert manifest["canvas_excerpts"] == [expected]
    assert json.loads(manifest["inputs"])["canvas_excerpts"] == [expected]
    assert manifest["sources"] == []
    assert set(manifest["papers"]) == {case["paper"]}
    assert qa_memory_state.check(_basis(harness), question, manifest) == ((), ())
    assert run_on_demand(harness.ctx).ok
    call = next(call for call in harness.llm.calls if call.task == "ask")
    assert case["quote"] in call.user and ABSTRACT_LABEL in call.user
    answer = qa.answer(harness.ctx, question.id)
    assert answer.context == manifest and not answer.statements[0].citations
    assert check_answers(_basis(harness))[0].status == "current"


@pytest.mark.parametrize("excerpt_case", ["abstract"], indirect=True)
def test_abstract_context_cannot_be_promoted_to_page_citation(harness, excerpt_case):
    harness.llm.overrides["ask"] = {
        "statements": [
            {
                "text": "An invented page citation.",
                "citations": [
                    {"paper_id": excerpt_case["paper"], "page": 0, "quote": excerpt_case["quote"]}
                ],
            }
        ]
    }
    question, _ = _queue(harness, excerpt_case)
    assert run_on_demand(harness.ctx).ok
    statement = qa.answer(harness.ctx, question.id).statements[0]
    assert not statement.citations and statement.inference


def _install_race(harness, desk, case, monkeypatch, *, phase, change):
    if phase == "during":
        original = type(harness.llm).complete

        def mutate_during(self, request):
            result = original(self, request)
            if request.task == "ask":
                _mutate(harness, desk, case, change)
            return result

        monkeypatch.setattr(type(harness.llm), "complete", mutate_during)
        return None
    original_token = qa_memory_run.state_token
    calls = []

    def mutate_after_check(basis, manifest):
        token = original_token(basis, manifest)
        if not calls:
            _mutate(harness, desk, case, change)
        calls.append(True)
        return token

    monkeypatch.setattr(qa_memory_run, "state_token", mutate_after_check)
    return calls


@pytest.mark.parametrize("excerpt_case", ["fulltext", "abstract"], indirect=True)
@pytest.mark.parametrize("phase", ["before", "during", "final_lock", "saved"])
@pytest.mark.parametrize("change", ["edit", "remove", "original"])
def test_selected_excerpt_changes_invalidate_frozen_execution(
    harness, desk, excerpt_case, monkeypatch, *, phase, change
):
    question, payload = _queue(harness, excerpt_case)
    if phase == "saved":
        assert run_on_demand(harness.ctx).ok
        _mutate(harness, desk, excerpt_case, change)
        report = check_answers(_basis(harness))[0]
        assert report.status == "stale" and report.reasons
        assert qa.answer(harness.ctx, question.id) is not None
        assert harness.llm_calls("ask") == 1
        return
    calls = None
    if phase == "before":
        _mutate(harness, desk, excerpt_case, change)
    else:
        calls = _install_race(harness, desk, excerpt_case, monkeypatch, phase=phase, change=change)
    with pytest.raises(PermanentError, match="重新提问"):
        qa.AskStage().process(harness.ctx, payload)
    assert qa.answer(harness.ctx, question.id) is None
    assert harness.llm_calls("ask") == (0 if phase == "before" else 1)
    if phase == "final_lock":
        assert len(calls) == 2


@pytest.mark.parametrize("excerpt_case", ["fulltext", "abstract"], indirect=True)
def test_new_excerpt_does_not_expand_old_inputs_or_final_state(harness, desk, excerpt_case):
    case = excerpt_case
    question, payload = _queue(harness, case)
    manifest = payload["context"]
    token = qa_memory_state.state_token(_basis(harness), manifest)
    late = helpers.seed_paper(harness, "late-excerpt-paper")
    node = helpers.add_node(
        desk,
        case["base"],
        "excerpt",
        paper_id=late.id,
        quote=late.abstract,
        excerpt_source="abstract",
    )
    assert qa_memory_state.check(_basis(harness), question, manifest) == ((), ())
    assert qa_memory_state.state_token(_basis(harness), manifest) == token
    assert run_on_demand(harness.ctx).ok
    call = next(call for call in harness.llm.calls if call.task == "ask")
    assert manifest["inputs"] in call.user and node not in call.user and late.id not in call.user
    assert qa.answer(harness.ctx, question.id).context == manifest
    assert check_answers(_basis(harness))[0].status == "current"


def test_large_early_canvas_documents_cannot_starve_later_answer_card_fts(harness, desk):
    base = helpers.new_canvas(desk)
    for paper_id in ("A0-large", "A1-large"):
        item = helpers.seed_paper(harness, paper_id)
        text = "Unrelated measurement background. " * 32_000
        assert len(text) > 1_000_000
        source(harness, item.id, text, blocks=(Block("text", text, 2),))
        helpers.add_node(desk, base, "paper", paper_id=item.id)
    target = helpers.seed_paper(harness, "Z-card-paper")
    helpers.add_node(desk, base, "paper", paper_id=target.id)
    card = canvas_qa._card(harness, target.id)
    hits = harness.ctx.store.search.qa_hits("sparse alignment", (target.id,), limit=64)
    assert any(hit.id == card.id and hit.kind == "answer_card" for hit in hits)
    question, payload = _queue(harness, {"id": base.rsplit("/", 1)[1]})
    sources = payload["context"]["sources"]
    assert any(row["source_id"] == "answer_card:" + card.id for row in sources)
    harness.llm.overrides["ask"] = {
        "statements": [
            {
                "text": "The user's alignment answer survives document scanning.",
                "citations": [],
                "note_citations": [
                    {
                        "paper_id": target.id,
                        "source_id": "answer_card:" + card.id,
                        "kind": "note",
                        "quote": card.text,
                    }
                ],
            }
        ]
    }
    assert run_on_demand(harness.ctx).ok
    assert (
        qa.answer(harness.ctx, question.id).statements[0].note_citations[0].source_id
        == "answer_card:" + card.id
    )
