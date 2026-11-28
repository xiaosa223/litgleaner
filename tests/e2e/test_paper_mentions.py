import pytest
from sqlalchemy import event

from litgleaner.application import guide_input, memory, reader, reading_memory
from litgleaner.application.memory_admission import MemoryAdmissionStage
from litgleaner.domain.reading import NewAnnotation
from tests.e2e.memory_helpers import add, citation
from tests.e2e.reading_memory_helpers import block_external, note, one, papers
from tests.e2e.relate_helpers import source
from tests.e2e.test_guidance_api import _client, _enable, _generate


def test_annotation_mentions_and_citation_metadata_follow_latest_user_body(harness):
    anchor = add(harness, "Anchor")
    target = add(harness, "DART: A Recursive Alignment Technique")
    add(harness, "Outside Method", library=False)
    reader.set_reading_state(harness.ctx, target, "read", None)
    citation(harness, anchor, target=target)
    with _client(harness) as client:
        client.post(
            f"/api/papers/{target}/annotations",
            json={"kind": "note", "body": "My latest target note\nFurther detail"},
        )
        result = client.post(
            f"/api/papers/{anchor}/annotations",
            json={"kind": "note", "page": 3, "body": "DARTS, ＤＡＲＴ, Outside Method and Anchor"},
        )
        assert result.status_code == 201
        annotation_id = result.json()["id"]
        base = f"/api/papers/{anchor}"
        (mention,) = client.get(f"{base}/reading-memory").json()["mentions"]
        assert client.get(f"{base}/memory-facts").json()["mentions"] == [mention]
        assert client.get(f"/api/papers/{target}/reading-memory").json()["mentions"] == [mention]
        assert mention["source_kind"] == "annotation"
        assert mention["source_paper_id"] == anchor and mention["source_paper_title"] == "Anchor"
        assert mention["target_paper_id"] == target
        assert mention["matched_term"] == "DART" and mention["page"] == 3
        assert mention["target_reading_status"] == "read"
        assert mention["target_note_excerpt"] == "My latest target note"
        (ref,) = client.get(f"{base}/citations").json()["outgoing"]
        assert ref["cited_reading_status"] == "read"
        assert ref["note_excerpt"] == "My latest target note"
        path = f"/api/annotations/{annotation_id}"
        assert client.patch(path, json={"body": "No linked term."}).status_code == 204
        assert client.get(f"{base}/reading-memory").json()["mentions"] == []
        assert client.patch(path, json={"body": "DART is relevant."}).status_code == 204
        assert client.get(f"{base}/reading-memory").json()["mentions"][0]["id"] == mention["id"]
        assert client.delete(path).status_code == 204
        assert client.get(f"{base}/reading-memory").json()["mentions"] == []
    assert harness.llm_calls() == 0


def test_admission_scans_archived_chunks_and_is_retry_safe(harness):
    anchor = add(harness, "Anchor")
    target = add(harness, "Dual Attention: Efficient Retrieval")
    add(harness, "Experiment Setup: A Study")
    duplicate_title = "Conflicting Short Title"
    add(harness, f"{duplicate_title}: First Work")
    add(harness, f"{duplicate_title}: Second Work")
    source(
        harness,
        anchor,
        f"We reuse Dual Attention, although {duplicate_title} and Dual Attentions differ.",
    )
    reader.set_reading_state(harness.ctx, anchor, "reading", None)
    job = harness.ctx.store.jobs.get(f"memory_admit:{anchor}")
    stage = MemoryAdmissionStage()
    stage.process(harness.ctx, job.payload)
    (row,) = harness.ctx.store.mentions.for_paper(anchor, 50)
    assert row.target_paper_id == target and row.source.kind == "paper_body"
    assert row.page == 2 and row.matched_term == "Dual Attention"
    harness.clock.advance(days=1)
    stage.process(harness.ctx, job.payload)
    assert [r.id for r in harness.ctx.store.mentions.for_paper(anchor, 50)] == [row.id]
    assert harness.llm_calls() == 0


def test_answer_save_indexes_mention_without_calling_evaluation(harness):
    _enable(harness)
    anchor = add(harness, "Anchor")
    target = add(harness, "Model Variance: A Robust Estimator")
    source(harness, anchor, "Accurate calibration helps quantify the error in this benchmark.")
    with _client(harness) as client:
        guide = _generate(harness, client, anchor)["view"]["guide"]
        path = f"/api/papers/{anchor}/guide/{guide['id']}/answers"
        answer = {"question_index": 0, "text": "Compare against Model Variance.", "evaluate": False}
        assert client.post(path, json=answer).status_code == 201
        assert client.post(path, json=answer).status_code == 201
        (row,) = client.get(f"/api/papers/{anchor}/reading-memory").json()["mentions"]
        assert row["source_kind"] == "answer_card" and row["target_paper_id"] == target
        assert row["page"] is None and row["snippet"] == answer["text"]
    assert harness.llm_calls("evaluate") == 0


def test_guide_input_prefers_verified_read_peers_and_fingerprints_their_notes(harness):
    anchor, read, queued, stale = papers(harness, 4)
    ctx = harness.ctx
    reader.set_reading_state(ctx, read, "read", None)
    one(harness, anchor, queued, name="queued", created="2026-02-01")
    one(harness, anchor, read, name="read")
    one(harness, anchor, stale, name="stale", stale=True)
    before = guide_input.prepare(ctx, anchor)
    peers = before.data["verified_library_peers"]
    assert [peer["paper_id"] for peer in peers] == [read, queued]
    assert peers[0]["summary"] and peers[0]["reading_status"] == "read"
    note(harness, read, "A comparison point from my note.")
    after = guide_input.prepare(ctx, anchor)
    assert (
        after.data["verified_library_peers"][0]["user_note"] == "A comparison point from my note."
    )
    assert after.fingerprint != before.fingerprint
    assert harness.llm_calls() == 0


@pytest.mark.parametrize("projection,expected", [(memory.facts, 10), (reading_memory.view, 12)])
def test_mention_projections_batch_peer_notes_without_per_mention_queries(
    harness, monkeypatch, projection, expected
):
    anchor = add(harness, "Anchor")
    titles = [f"Distinct Method {number:02d}" for number in range(10)]
    for title in titles:
        target = add(harness, title)
        note(harness, target, f"My note about {title}.")
    reader.add_annotation(
        harness.ctx, NewAnnotation(anchor, "note", 3, None, None, "; ".join(titles))
    )
    block_external(harness, monkeypatch)
    statements = []

    def capture(_connection, _cursor, sql, _params, _context, _many):
        statements.append(sql)

    engine = harness.ctx.store._db._engine
    event.listen(engine, "before_cursor_execute", capture)
    try:
        result = projection(harness.ctx, anchor)
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    assert len(result.mentions) == 10
    assert all(row.target_note_excerpt for row in result.mentions)
    assert sum(sql.startswith("SELECT") for sql in statements) == expected
    assert all(sql.startswith(("SELECT", "BEGIN")) for sql in statements)
