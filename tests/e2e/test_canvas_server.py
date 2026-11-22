import json

import pytest

from tests.e2e import canvas_http_helpers as helpers
from tests.e2e.canvas_http_helpers import (
    BASE,
    TOPIC,
    add_edge,
    add_node,
    authenticate,
    new_canvas,
    seed_paper,
)

canvas_ui = helpers.canvas_ui
desk = helpers.desk


def test_all_routes_return_observed_wire_contract(desk, harness, record_property):
    examples = []

    def call(method, path, status, **kwargs):
        response = desk.request(method, path, **kwargs)
        assert response.status_code == status, response.text
        assert bool(response.content) == (status != 204)
        body = response.json() if response.content else None
        examples.append({"method": method, "path": path, "status": status, "body": body})
        return body

    created = call(
        "POST", TOPIC, 201, json={"question": "What explains the result?", "goal_ids": ["g1"]}
    )
    base = f"{BASE}/{created['id']}"
    listed = call("GET", TOPIC, 200)
    assert listed == [{**created, "papers": 0, "notes": 0, "edges": 0}]
    updated = call("PATCH", base, 200, json={"question": "Which evidence explains the result?"})
    assert updated == {**created, "question": "Which evidence explains the result?"}
    new = call(
        "POST", f"{base}/nodes", 201, json={"kind": "note", "x": 12, "y": 24, "tag": "question"}
    )
    node_id = new["node"]["id"]
    assert new["checks"]["open_questions"] == [node_id]
    assert new["checks"]["lonely_notes"] == [node_id]
    node_path = f"/api/canvas-nodes/{node_id}"
    harness.clock.advance(hours=1)
    edited = call("PATCH", node_path, 200, json={"tag": "conclusion", "text": "My conclusion"})
    assert edited["node"]["decided_at"] == harness.ctx.today().isoformat()
    assert edited["checks"]["ungrounded_conclusions"] == [node_id]
    assert "deleted_at" not in edited["node"] and "deleted_with" not in edited["node"]
    seed_paper(harness)
    paper = add_node(desk, base, "paper", paper_id="P", label="Primary evidence")
    call("PUT", f"{base}/layout", 204, json={"items": [{"id": node_id, "x": 120, "y": 240}]})
    changed = _exercise_edge_lifecycle(call, base, paper, node_id)
    view = call("GET", base, 200)
    assert view["canvas"]["updated_at"] == harness.ctx.now_iso()
    assert next(n for n in view["nodes"] if n["id"] == node_id)["x"] == 120
    assert view["papers"][0]["authors"] == ["First", "Second", "Third"]
    assert view["edges"] == [changed["edge"]]
    call("DELETE", base, 204)
    assert desk.get(base).status_code == 404
    assert desk.get(TOPIC).json() == []
    record_property("canvas_http_examples", json.dumps(examples, ensure_ascii=False))


def _exercise_edge_lifecycle(call, base, paper, node_id):
    node_path = f"/api/canvas-nodes/{node_id}"
    linked = call(
        "POST",
        f"{base}/edges",
        201,
        json={"source_id": paper, "target_id": node_id, "type": "support"},
    )
    assert linked["checks"]["ungrounded_conclusions"] == []
    edge_id = linked["edge"]["id"]
    edge_path = f"/api/canvas-edges/{edge_id}"
    changed = call("PATCH", edge_path, 200, json={"type": "rebut", "flip": True, "answered": True})
    assert changed["edge"]["source_id"] == node_id and changed["edge"]["answered"] is True
    assert "deleted_at" not in changed["edge"] and "deleted_with" not in changed["edge"]
    removed = call("DELETE", edge_path, 200)
    assert removed["removed_edge_ids"] == [edge_id]
    restored = call("POST", f"{edge_path}/restore", 200)
    assert restored["restored_edge_ids"] == [edge_id]
    removed = call("DELETE", node_path, 200)
    assert removed["removed_edge_ids"] == [edge_id]
    restored = call("POST", f"{node_path}/restore", 200)
    assert restored["restored_edge_ids"] == [edge_id]
    return changed


def test_canvas_validation_sorting_and_deleted_parent(desk, harness):
    missing = "/api/topics/unknown/canvases"
    assert desk.get(missing).status_code == 404
    assert desk.post(missing, json={"question": "Q"}).status_code == 404
    for body in (
        {"question": ""},
        {"question": "\x00"},
        {"question": "x" * 301},
        {"question": "Q", "goal_ids": ["missing"]},
        {"question": "Q", "goal_ids": ["g1"] * 21},
    ):
        assert desk.post(TOPIC, json=body).status_code == 422
    older = new_canvas(desk)
    harness.clock.advance(minutes=1)
    newer = new_canvas(desk)
    assert [c["id"] for c in desk.get(TOPIC).json()] == [
        newer.rsplit("/", 1)[1],
        older.rsplit("/", 1)[1],
    ]
    harness.clock.advance(minutes=1)
    node = add_node(desk, older)
    assert desk.get(TOPIC).json()[0]["id"] == older.rsplit("/", 1)[1]
    assert desk.patch(older, json={"goal_ids": ["missing"]}).status_code == 422
    assert desk.patch(older, json={"question": None}).status_code == 422
    assert desk.patch(older, json={"goal_ids": ["g1"]}).json()["goal_ids"] == ["g1"]
    assert desk.delete(older).status_code == 204
    assert desk.delete(older).status_code == 404
    assert desk.patch(older, json={"question": "New"}).status_code == 404
    assert desk.post(f"{older}/nodes", json={"kind": "note", "x": 0, "y": 0}).status_code == 404
    assert desk.patch(f"/api/canvas-nodes/{node}", json={"text": "Lost"}).status_code == 404


@pytest.mark.parametrize(
    ("method", "path", "expected"),
    [
        ("GET", TOPIC, 200),
        ("GET", f"{BASE}/missing", 404),
        ("POST", TOPIC, 201),
        ("PATCH", f"{BASE}/missing", 404),
        ("DELETE", f"{BASE}/missing", 404),
        ("POST", f"{BASE}/missing/nodes", 422),
        ("PATCH", "/api/canvas-nodes/missing", 404),
        ("DELETE", "/api/canvas-nodes/missing", 404),
        ("POST", "/api/canvas-nodes/missing/restore", 404),
        ("PUT", f"{BASE}/missing/layout", 422),
        ("POST", f"{BASE}/missing/edges", 422),
        ("PATCH", "/api/canvas-edges/missing", 404),
        ("DELETE", "/api/canvas-edges/missing", 404),
        ("POST", "/api/canvas-edges/missing/restore", 404),
    ],
)
def test_canvas_routes_use_local_security_guard(canvas_ui, method, path, expected):
    json_body = (
        {"question": "Q"}
        if path == TOPIC and method == "POST"
        else ({} if method in {"POST", "PATCH", "PUT"} else None)
    )
    assert canvas_ui.request(method, path, json=json_body).status_code == 401
    csrf = authenticate(canvas_ui)
    guarded = expected if method == "GET" else 403
    assert canvas_ui.request(method, path, json=json_body).status_code == guarded
    assert (
        canvas_ui.request(
            method, path, json=json_body, headers={**csrf, "Host": "foreign.test"}
        ).status_code
        == 400
    )
    assert (
        canvas_ui.request(
            method, path, json=json_body, headers={**csrf, "Origin": "https://foreign.test"}
        ).status_code
        == 403
    )
    assert canvas_ui.request(method, path, json=json_body, headers=csrf).status_code == expected


def test_edge_rules_and_restore_conflicts(desk):
    base = new_canvas(desk)
    a, b = add_node(desk, base), add_node(desk, base)
    other = add_node(desk, new_canvas(desk))
    api = f"{base}/edges"
    path = f"/api/canvas-edges/{add_edge(desk, base, a, b, 'related')}"
    for source, target, kind, status in (
        (a, b, "related", 422),
        (b, a, "related", 422),
        (b, a, "support", 422),
        (a, a, "support", 422),
        (a, other, "support", 404),
        (a, "missing", "support", 404),
    ):
        assert (
            desk.post(
                api, json={"source_id": source, "target_id": target, "type": kind}
            ).status_code
            == status
        )
    assert desk.patch(path, json={"flip": True}).status_code == 422
    assert desk.patch(path, json={"answered": False}).status_code == 422
    edge = desk.patch(path, json={"type": "rebut", "answered": True, "flip": True}).json()["edge"]
    assert (edge["source_id"], edge["target_id"], edge["answered"]) == (b, a, True)
    assert desk.patch(path, json={"type": "example"}).json()["edge"]["answered"] is False
    direct = add_edge(desk, base, a, b, "cause")
    assert desk.patch(path, json={"flip": True}).status_code == 422
    assert desk.patch(path, json={"type": "contrast"}).status_code == 422
    assert desk.delete(path).status_code == 200
    assert desk.delete(path).status_code == 404
    replacement = add_edge(desk, base, b, a)
    assert desk.post(f"{path}/restore").status_code == 422
    assert desk.delete(f"/api/canvas-edges/{replacement}").status_code == 200
    assert desk.delete(f"/api/canvas-edges/{direct}").status_code == 200
    assert desk.delete(f"/api/canvas-nodes/{a}").status_code == 200
    assert desk.post(f"{path}/restore").status_code == 404


def test_node_restore_revives_edges_after_both_endpoints_return(desk, harness):
    seed_paper(harness)
    base = new_canvas(desk)
    a, b = add_node(desk, base, "paper", paper_id="P"), add_node(desk, base)
    assert (
        desk.post(
            f"{base}/nodes", json={"kind": "paper", "x": 0, "y": 0, "paper_id": "P"}
        ).status_code
        == 422
    )
    e = add_edge(desk, base, a, b)
    a_path, b_path = f"/api/canvas-nodes/{a}", f"/api/canvas-nodes/{b}"
    assert desk.post(f"{a_path}/restore").status_code == 404
    assert desk.delete(a_path).json()["removed_edge_ids"] == [e]
    assert desk.delete(b_path).json()["removed_edge_ids"] == []
    assert desk.patch(a_path, json={"x": 0}).status_code == 404
    replacement = add_node(desk, base, "paper", paper_id="P")
    assert desk.post(f"{a_path}/restore").status_code == 422
    assert desk.delete(f"/api/canvas-nodes/{replacement}").status_code == 200
    assert desk.post(f"{a_path}/restore").json()["restored_edge_ids"] == []
    assert desk.post(f"{b_path}/restore").json()["restored_edge_ids"] == [e]
    assert desk.delete(a_path).json()["removed_edge_ids"] == [e]
    assert desk.post(f"{a_path}/restore").json()["restored_edge_ids"] == [e]
    summary = desk.get(TOPIC).json()[0]
    assert (summary["papers"], summary["notes"], summary["edges"]) == (1, 1, 1)


@pytest.mark.parametrize(
    "field",
    [
        {"question": "　 \t "},
        {"question": "A\x00B"},
        {"goal_ids": ["g1", "g1"]},
    ],
)
def test_canvas_create_and_patch_reject_invalid_questions_and_goals(desk, field):
    base = new_canvas(desk)
    assert desk.post(TOPIC, json={"question": "Valid", **field}).status_code == 422
    assert desk.patch(base, json=field).status_code == 422


def test_canvas_questions_are_trimmed(desk):
    created = desk.post(TOPIC, json={"question": "\t Why?  "}).json()
    assert created["question"] == "Why?"
    updated = desk.patch(f"{BASE}/{created['id']}", json={"question": " How?　"}).json()
    assert updated["question"] == "How?"
