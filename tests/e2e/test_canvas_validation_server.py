import pytest

from litgleaner.application import canvas_view
from litgleaner.application.documents import save_document
from litgleaner.domain.canvas import CanvasEdge
from litgleaner.domain.document import DOCUMENT_SCHEMA_VERSION, Block, NormalizedDocument
from litgleaner.ports.store import FullTextState
from tests.e2e import canvas_http_helpers as helpers
from tests.e2e.canvas_http_helpers import PAGE, add_edge, add_node, new_canvas, seed_paper

canvas_ui = helpers.canvas_ui
desk = helpers.desk


@pytest.mark.parametrize("size", [0, -1, 100_001])
def test_size_bounds_apply_to_create_patch_and_layout(desk, size):
    base = new_canvas(desk)
    note = add_node(desk, base, w=100_000, h=None)
    assert (
        desk.post(f"{base}/nodes", json={"kind": "note", "x": 0, "y": 0, "w": size}).status_code
        == 422
    )
    assert desk.patch(f"/api/canvas-nodes/{note}", json={"h": size}).status_code == 422
    assert (
        desk.put(
            f"{base}/layout", json={"items": [{"id": note, "x": 0, "y": 0, "h": size}]}
        ).status_code
        == 422
    )


@pytest.mark.parametrize(
    ("kind", "field", "value"),
    [
        ("paper", "label", "A\x00B"),
        ("note", "text", "A\x00B"),
        ("frame", "name", "A\x00B"),
        ("excerpt", "quote", "A\x00B"),
        ("paper", "paper_id", "x" * 201),
    ],
)
def test_node_create_rejects_nul_and_oversize_ids(desk, harness, kind, field, value):
    seed_paper(harness)
    fields = {
        "paper": {"paper_id": "P"},
        "note": {},
        "frame": {"name": "Frame", "w": 40, "h": 40},
        "excerpt": {"paper_id": "P", "excerpt_source": "abstract"},
    }
    base = new_canvas(desk)
    response = desk.post(
        f"{base}/nodes", json={"kind": kind, "x": 0, "y": 0, **fields[kind], field: value}
    )
    assert response.status_code == 422
    if "\x00" in value:
        assert response.json()["detail"] == "文本不能包含 NUL 字符"


def test_note_patch_validates_change_mind_and_layout_validates_ids(desk):
    base = new_canvas(desk)
    note = add_node(desk, base)
    path = f"/api/canvas-nodes/{note}"
    for value in ("A\x00B", "字" * 1001):
        assert desk.patch(path, json={"change_mind": value}).status_code == 422
    assert desk.patch(path, json={"change_mind": "字" * 1000}).status_code == 200
    assert (
        desk.put(f"{base}/layout", json={"items": [{"id": "x" * 201, "x": 0, "y": 0}]}).status_code
        == 422
    )


def test_edge_reason_and_ids_are_validated(desk):
    base = new_canvas(desk)
    a, b = add_node(desk, base), add_node(desk, base)
    edge = {"source_id": a, "target_id": b, "type": "support"}
    assert desk.post(f"{base}/edges", json={**edge, "reason": "A\x00B"}).status_code == 422
    assert desk.post(f"{base}/edges", json={**edge, "target_id": "x" * 201}).status_code == 422
    edge_id = add_edge(desk, base, a, b)
    assert desk.patch(f"/api/canvas-edges/{edge_id}", json={"reason": "A\x00B"}).status_code == 422


@pytest.mark.parametrize("frame_first", [True, False])
def test_frame_edges_are_rejected_on_create_and_both_restore_paths(desk, harness, frame_first):
    base = new_canvas(desk)
    note = add_node(desk, base)
    frame = add_node(desk, base, "frame", name="Group", w=40, h=40)
    a, b = (frame, note) if frame_first else (note, frame)
    response = desk.post(f"{base}/edges", json={"source_id": a, "target_id": b, "type": "support"})
    assert response.status_code == 422, response.text

    now = harness.ctx.now_iso()
    repo = harness.ctx.store.canvases
    stored = CanvasEdge("old-edge", base.rsplit("/", 1)[1], a, b, "support", now, now)
    repo.save_edge(stored, new=True)
    node_path = f"/api/canvas-nodes/{note}"
    assert desk.delete(node_path).json()["removed_edge_ids"] == [stored.id]
    assert desk.post(f"{node_path}/restore").status_code == 422
    assert repo.get_node(note).deleted_at is not None
    repo.restore_node(note, now)
    assert desk.post(f"/api/canvas-edges/{stored.id}/restore").status_code == 422
    assert repo.get_edge(stored.id).deleted_at is not None


@pytest.mark.parametrize("canvas_deleted", [False, True])
def test_excerpt_loads_original_outside_write_transaction(
    desk, harness, monkeypatch, canvas_deleted
):
    paper = seed_paper(harness)
    ctx = harness.ctx
    doc = NormalizedDocument(
        DOCUMENT_SCHEMA_VERSION,
        "a" * 64,
        "offline",
        paper.title,
        (Block("text", PAGE, 0),),
        (),
        "ok",
    )
    key, _ = save_document(ctx, doc)
    ctx.store.papers.save_fulltext(FullTextState(paper.id, "parsed", doc_key=key), ctx.now_iso())
    load = canvas_view.load_document
    base = new_canvas(desk)
    canvas_id = base.rsplit("/", 1)[1]

    def load_outside_transaction(context, doc_key):
        assert ctx.store._db._active is None
        original = load(context, doc_key)
        harness.clock.advance(minutes=1)
        if canvas_deleted:
            ctx.store.canvases.delete(canvas_id, ctx.now_iso())
        return original

    monkeypatch.setattr(canvas_view, "load_document", load_outside_transaction)
    base = new_canvas(desk)
    add_node(
        desk, base, "excerpt", paper_id=paper.id, quote=PAGE, page=0, excerpt_source="fulltext"
    )
