from types import SimpleNamespace

import pytest
from sqlalchemy import event
from sqlalchemy.exc import IntegrityError

from litgleaner.application import canvas
from litgleaner.domain.canvas import Canvas, CanvasEdge, CanvasNode
from litgleaner.domain.paper import Paper
from litgleaner.infra.db.migrate import upgrade_database
from litgleaner.infra.db.store import SqlStore

_NOW = "2026-11-22T00:00:00+00:00"
_LATER = "2026-11-22T01:00:00+00:00"


@pytest.fixture
def store(tmp_path):
    url = f"sqlite:///{tmp_path / 'canvas.db'}"
    upgrade_database(url)
    store = SqlStore(url)
    store.canvases.add(Canvas("c", "topic", "Why?", ("goal",), _NOW, _NOW))
    store.papers.insert(Paper("p", "Paper", "paper", None, (), None, None, None, _NOW))
    yield store
    store.dispose()


def _node(node_id, kind="note", canvas_id="c", **fields):
    if kind == "note":
        fields = {"text": "", "tag": "idea", **fields}
    return CanvasNode(node_id, canvas_id, kind, 0, 0, _NOW, _NOW, **fields)


def _edge(edge_id, source="a", target="b", canvas_id="c"):
    return CanvasEdge(edge_id, canvas_id, source, target, "support", _NOW, _NOW)


def test_restore_only_edges_deleted_by_the_same_operation(store):
    repo = store.canvases
    for node_id in ("a", "b", "d"):
        repo.save_node(_node(node_id), new=True)
    repo.save_edge(_edge("manual"), new=True)
    repo.delete_edge("manual", _LATER)
    repo.save_edge(_edge("cascade", target="d"), new=True)

    with store.atomic():
        repo.delete_node("a", _LATER, "op")
        repo.delete_incident_edges("c", "a", _LATER, "op")
    assert [n.id for n in repo.nodes("c")] == ["b", "d"]
    assert repo.edges("c") == ()
    assert repo.get_node("a").deleted_with == "op"
    assert repo.get_edge("cascade").deleted_with == "op"
    assert repo.get_edge("manual").deleted_with is None
    assert repo.list_for_topic("topic")[0].notes == 2
    assert repo.list_for_topic("topic")[0].edges == 0

    with store.atomic():
        repo.restore_node("a", _LATER)
        repo.restore_edges(tuple(edge.id for edge in repo.cascaded_edges("c", "op")), _LATER)
    assert repo.get_node("a").deleted_at is None
    assert repo.get_edge("cascade").deleted_with is None
    assert repo.get_edge("manual").deleted_at == _LATER
    assert repo.list_for_topic("topic")[0].edges == 1

    repo.delete("c", _LATER)
    assert repo.get("c") is None
    assert repo.list_for_topic("topic") == ()


def test_active_uniqueness_and_restore_conflicts_are_backed_by_indexes(store):
    repo = store.canvases
    repo.save_node(_node("a", "paper", paper_id="p"), new=True)
    repo.save_node(_node("b"), new=True)
    with pytest.raises(IntegrityError, match="UNIQUE constraint failed"):
        repo.save_node(_node("replacement", "paper", paper_id="p"), new=True)
    repo.delete_node("a", _LATER, "op")
    repo.save_node(_node("replacement", "paper", paper_id="p"), new=True)
    with pytest.raises(IntegrityError, match="UNIQUE constraint failed"):
        repo.restore_node("a", _LATER)
    repo.save_edge(_edge("1", source="replacement"), new=True)
    with pytest.raises(IntegrityError, match="UNIQUE constraint failed"):
        repo.save_edge(_edge("2", source="replacement"), new=True)
    repo.delete_edge("1", _LATER)
    repo.save_edge(_edge("2", source="replacement"), new=True)
    with pytest.raises(IntegrityError, match="UNIQUE constraint failed"):
        repo.restore_edges(("1",), _LATER)
    assert [edge.id for edge in repo.edges("c")] == ["2"]
    assert repo.get_edge("1").deleted_at == _LATER


@pytest.mark.parametrize(
    "node",
    [
        _node("bad", "paper"),
        _node("bad", "excerpt", paper_id="p", quote="valid phrase", excerpt_source="fulltext"),
        _node("bad", "excerpt", paper_id="p", bbox=(0, 0, 1001, 1000)),
        _node("bad", "note", tag=None),
        _node("bad", "frame", name="Group", w=40, h=39),
    ],
)
def test_kind_constraints_reject_incomplete_rows(store, node):
    with pytest.raises(IntegrityError, match="ck_canvas_node_kind"):
        store.canvases.save_node(node, new=True)


def test_foreign_keys_and_bbox_constraints_hold_in_sql(store):
    repo = store.canvases
    repo.add(Canvas("other", "topic", "Other?", (), _NOW, _NOW))
    repo.save_node(_node("a"), new=True)
    repo.save_node(_node("b", canvas_id="other"), new=True)
    with pytest.raises(IntegrityError, match="FOREIGN KEY"):
        repo.save_edge(_edge("cross"), new=True)
    with pytest.raises(IntegrityError, match="ck_canvas_edge_endpoints"):
        repo.save_edge(_edge("loop", target="a"), new=True)
    excerpt = _node(
        "bad",
        "excerpt",
        paper_id="p",
        quote="valid phrase",
        excerpt_source="abstract",
        bbox=(0, 0, 1001, 1000),
    )
    with pytest.raises(IntegrityError, match="ck_canvas_node_bbox"):
        repo.save_node(excerpt, new=True)


@pytest.mark.parametrize("first_deleted", ["b", "a"])
@pytest.mark.parametrize("first_restored", ["b", "a"])
def test_cascade_recovers_when_last_endpoint_is_restored(store, first_deleted, first_restored):
    ctx = SimpleNamespace(store=store, now_iso=lambda: _LATER)
    repo = store.canvases
    for node_id in ("a", "b", "d"):
        repo.save_node(_node(node_id), new=True)
    repo.save_edge(_edge("manual", target="d"), new=True)
    canvas.delete_edge(ctx, "manual")
    repo.save_edge(_edge("cascade"), new=True)

    assert canvas.delete_node(ctx, first_deleted).removed_edge_ids == ("cascade",)
    assert canvas.delete_node(ctx, "a" if first_deleted == "b" else "b").removed_edge_ids == ()
    assert canvas.restore_node(ctx, first_restored).restored_edge_ids == ()
    assert repo.edges("c") == ()
    remaining = "a" if first_restored == "b" else "b"
    assert canvas.restore_node(ctx, remaining).restored_edge_ids == ("cascade",)
    assert [edge.id for edge in repo.edges("c")] == ["cascade"]
    assert repo.get_edge("manual").deleted_at == _LATER


@pytest.mark.parametrize(("dimension", "value"), [("w", 0), ("h", -1), ("w", 100_001)])
def test_size_constraints_hold_in_sql(store, dimension, value):
    with pytest.raises(IntegrityError, match="ck_canvas_node_size"):
        store.canvases.save_node(_node("bad", **{dimension: value}), new=True)


def _view_selects(store, paper_count):
    queries = []
    engine = store._db._engine

    def capture(_conn, _cursor, sql, *_args):
        if sql.startswith("SELECT"):
            queries.append(sql)

    event.listen(engine, "before_cursor_execute", capture)
    try:
        assert len(canvas.view(SimpleNamespace(store=store), "c").papers) == paper_count
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    return len(queries)


def test_canvas_view_select_count_is_fixed_across_paper_counts(store):
    empty = _view_selects(store, 0)
    store.canvases.save_node(_node("p-node", "paper", paper_id="p"), new=True)
    one_paper = _view_selects(store, 1)
    with store.atomic():
        for index in range(500):
            pid = f"p-{index}"
            store.papers.insert(Paper(pid, pid, pid, None, (), None, None, None, _NOW))
            store.canvases.save_node(_node(pid, "paper", paper_id=pid), new=True)
    assert _view_selects(store, 501) == one_paper == empty == 8


def test_canvas_view_skips_missing_paper(store, monkeypatch):
    store.canvases.save_node(_node("p-node", "paper", paper_id="p"), new=True)
    monkeypatch.setattr(store.papers, "get_many", lambda _ids: {})
    result = canvas.view(SimpleNamespace(store=store), "c")
    assert [node.id for node in result.nodes] == ["p-node"]
    assert result.papers == ()
