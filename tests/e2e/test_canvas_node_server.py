from dataclasses import replace

import pytest
from sqlalchemy import select

from litgleaner.application import corrections
from litgleaner.application.documents import save_document
from litgleaner.domain.canvas import CanvasEdge, CanvasNode
from litgleaner.domain.citation import Citation
from litgleaner.domain.document import DOCUMENT_SCHEMA_VERSION, Block, NormalizedDocument
from litgleaner.infra.config import load_config
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import canvas_note_revision
from litgleaner.ports.store import FullTextState
from tests.e2e import canvas_http_helpers as helpers
from tests.e2e.canvas_http_helpers import ABSTRACT, PAGE, add_node, new_canvas, seed_paper

canvas_ui = helpers.canvas_ui
desk = helpers.desk


@pytest.mark.parametrize(
    "fields",
    [
        {"kind": "paper"},
        {"kind": "note", "label": None},
        {"kind": "note", "text": "x" * 4001},
        {"kind": "paper", "paper_id": "P", "label": "x" * 41},
        {"kind": "excerpt", "paper_id": "P", "quote": PAGE, "excerpt_source": "fulltext"},
        {
            "kind": "excerpt",
            "paper_id": "P",
            "quote": PAGE,
            "excerpt_source": "fulltext",
            "bbox": [0, 0, 1001, 1000],
        },
        {"kind": "frame", "name": "Group", "w": 39, "h": 40},
        {"kind": "frame", "name": "Group", "w": 40},
        {"kind": "frame", "name": "", "w": 40, "h": 40},
        {"kind": "frame", "name": "\x00", "w": 40, "h": 40},
        {"kind": "note", "x": 1_000_001},
        {"kind": "note", "x": True},
    ],
)
def test_node_create_rejects_invalid_kind_fields_and_geometry(desk, fields):
    base = new_canvas(desk)
    response = desk.post(f"{base}/nodes", json={"x": 0, "y": 0, **fields})
    assert response.status_code == 422, response.text
    nonfinite = desk.post(
        f"{base}/nodes",
        content='{"kind":"note","x":1e9999,"y":0}',
        headers={"Content-Type": "application/json"},
    )
    assert nonfinite.status_code == 422


def test_excerpt_provenance_and_paper_view_share_current_facts(desk, harness):
    first, second = _seed_paper_view_facts(harness)
    base = new_canvas(desk)
    add_node(desk, base, "paper", paper_id=first.id)
    add_node(desk, base, "excerpt", paper_id=first.id, quote=ABSTRACT, excerpt_source="abstract")
    excerpt = add_node(
        desk, base, "excerpt", paper_id=second.id, quote=ABSTRACT, excerpt_source="abstract"
    )
    located = add_node(
        desk,
        base,
        "excerpt",
        paper_id=first.id,
        quote=PAGE,
        excerpt_source="fulltext",
        page=1,
        bbox=[0, 1, 999, 1000],
    )
    _check_missing_excerpt_provenance(desk, base, first.id)
    _seed_canvas_citations(harness.ctx, first.id, second.id)
    view = desk.get(base).json()
    assert view["citations"] == [{"citing_paper_id": first.id, "cited_paper_id": second.id}]
    assert len(view["papers"]) == 2
    assert view["papers"][0] == {
        "paper_id": first.id,
        "title": "Corrected title",
        "year": 2026,
        "venue": "Corrected venue",
        "authors": ["One", "Two", "Three"],
        "reading_status": "reading",
        "has_pdf": True,
        "abstract": ABSTRACT,
    }
    assert view["papers"][1]["paper_id"] == second.id
    assert next(node for node in view["nodes"] if node["id"] == located)["bbox"] == [
        0,
        1,
        999,
        1000,
    ]
    assert (
        desk.patch(f"/api/canvas-nodes/{excerpt}", json={"text": "Not editable"}).status_code == 422
    )


def _seed_paper_view_facts(harness):
    ctx = harness.ctx
    first = seed_paper(harness)
    second = seed_paper(harness, "Q")
    seed_paper(harness, "outside")
    corrections.save(
        ctx,
        first.id,
        {
            "title": "Corrected title",
            "authors": "One; Two; Three; Four",
            "venue": "Corrected venue",
            "published_at": "2026-01-02",
        },
    )
    ctx.store.reader.set_state(first.id, "reading", None, ctx.now_iso())
    doc = NormalizedDocument(
        DOCUMENT_SCHEMA_VERSION,
        "a" * 64,
        "offline",
        first.title,
        (Block("text", "First page text", 0), Block("text", PAGE, 1)),
        (),
        "ok",
    )
    doc_key, _ = save_document(ctx, doc)
    ctx.store.papers.save_fulltext(
        FullTextState(first.id, "parsed", pdf_sha256="a" * 64, doc_key=doc_key), ctx.now_iso()
    )
    return first, second


def _check_missing_excerpt_provenance(desk, base, paper_id):
    for quote, kind, extra in (
        ("Fabricated quotation about these techniques", "abstract", {}),
        (PAGE, "fulltext", {"page": 0}),
        (PAGE, "fulltext", {"page": 100}),
    ):
        response = desk.post(
            f"{base}/nodes",
            json={
                "kind": "excerpt",
                "x": 0,
                "y": 0,
                "paper_id": paper_id,
                "quote": quote,
                "excerpt_source": kind,
                **extra,
            },
        )
        assert response.status_code == 422
        assert response.json()["detail"] == "摘句和原文对不上"
    assert (
        desk.post(
            f"{base}/nodes", json={"kind": "paper", "x": 0, "y": 0, "paper_id": "missing"}
        ).status_code
        == 404
    )


def _seed_canvas_citations(ctx, first_id, second_id):
    citation = Citation(
        first_id, "1", "Reference", "fixture", 1, second_id, None, (), (), (), None, ctx.now_iso()
    )
    for entry in (
        citation,
        replace(citation, position="2"),
        replace(citation, position="3", cited_paper_id="outside"),
        replace(citation, position="4", cited_paper_id=first_id),
        replace(citation, position="5", cited_paper_id=None),
    ):
        assert ctx.store.citations.add(entry)


def test_node_patch_revisions_and_layout_rollback(desk, harness):
    base = new_canvas(desk)
    note = add_node(desk, base, text="", tag="question")
    frame = add_node(desk, base, "frame", name="Group", w=40, h=50)
    path = f"/api/canvas-nodes/{note}"
    assert desk.patch(path, json={"resolved": True}).json()["checks"]["open_questions"] == []
    assert desk.patch(path, json={"name": "Wrong kind"}).status_code == 422
    first = desk.patch(path, json={"tag": "conclusion", "text": "A conclusion"}).json()["node"]
    harness.clock.advance(days=1)
    assert desk.patch(path, json={"x": 14, "change_mind": "More samples"}).status_code == 200
    assert desk.patch(path, json={"tag": "gap"}).json()["node"]["decided_at"] == first["decided_at"]
    assert (
        desk.patch(path, json={"tag": "conclusion"}).json()["node"]["decided_at"]
        == first["decided_at"]
    )
    assert desk.patch(path, json={"text": "A conclusion"}).status_code == 200
    db = Database(load_config(harness.root / "config").database_url)
    try:
        rows = db.fetch(
            select(canvas_note_revision).order_by(
                canvas_note_revision.c.created_at, canvas_note_revision.c.id
            )
        )
        assert {(r.node_id, r.text, r.tag) for r in rows} == {
            (note, "", "question"),
            (note, "A conclusion", "gap"),
            (note, "A conclusion", "conclusion"),
        }
        assert len(rows) == 4
    finally:
        db.dispose()
    first_item = {"id": note, "x": 100, "y": 200}
    broken_frame = {"id": frame, "x": 0, "y": 0, "w": 39}
    layout = f"{base}/layout"
    assert desk.put(layout, json={"items": [first_item, broken_frame]}).status_code == 422
    assert (
        desk.put(layout, json={"items": [first_item, {**first_item, "id": "missing"}]}).status_code
        == 404
    )
    assert desk.put(layout, json={"items": [first_item] * 501}).status_code == 422
    assert desk.put(layout, json={"items": [first_item, first_item]}).status_code == 422
    assert next(n for n in desk.get(base).json()["nodes"] if n["id"] == note)["x"] == 14
    assert (
        desk.put(layout, json={"items": [first_item, {**broken_frame, "w": 41}]}).status_code == 204
    )
    assert next(n for n in desk.get(base).json()["nodes"] if n["id"] == frame)["h"] == 50


def test_active_canvas_limits_apply_to_both_create_and_restore(desk, harness):
    ctx = harness.ctx
    base = new_canvas(desk)
    canvas_id = base.rsplit("/", 1)[1]
    now = ctx.now_iso()
    with ctx.store.atomic():
        for index in range(1001):
            node = CanvasNode(str(index), canvas_id, "note", 0, 0, now, now, text="", tag="idea")
            ctx.store.canvases.save_node(node, new=True)
        ctx.store.canvases.delete_node("1000", now, "operation")
        for i in range(3001):
            edge = CanvasEdge(
                f"edge-{i}", canvas_id, str(i // 999), str(i % 999 + 1), "support", now, now
            )
            if edge.source_id == edge.target_id:
                edge = replace(edge, target_id="0")
            ctx.store.canvases.save_edge(edge, new=True)
        ctx.store.canvases.delete_edge("edge-3000", now)
    assert desk.post(f"{base}/nodes", json={"kind": "note", "x": 0, "y": 0}).status_code == 422
    assert desk.post("/api/canvas-nodes/1000/restore").status_code == 422
    assert (
        desk.post(
            f"{base}/edges", json={"source_id": "999", "target_id": "0", "type": "support"}
        ).status_code
        == 422
    )
    assert desk.post("/api/canvas-edges/edge-3000/restore").status_code == 422
