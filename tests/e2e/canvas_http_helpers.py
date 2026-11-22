import pytest
from fastapi.testclient import TestClient

from litgleaner.domain.paper import Paper
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.e2e.conftest import Harness

TOPIC = "/api/topics/alpha-topic/canvases"
BASE = "/api/canvases"
ABSTRACT = "The original abstract compares two measurement techniques."
PAGE = "The second page describes the original measurement protocol."


@pytest.fixture
def canvas_ui(harness: Harness):
    client = TestClient(
        create_app(harness.ctx, LocalSecurity(48135, launch_token="canvas-fixture"), None),
        base_url="http://127.0.0.1:48135",
    )
    with client:
        yield client


def authenticate(canvas_ui):
    assert (
        canvas_ui.get(
            "/launch", params={"token": "canvas-fixture"}, follow_redirects=False
        ).status_code
        == 303
    )
    token = canvas_ui.get("/api/session").json()["csrf_token"]
    assert token
    return {"X-CSRF-Token": token}


@pytest.fixture
def desk(canvas_ui):
    canvas_ui.headers.update(authenticate(canvas_ui))
    return canvas_ui


def new_canvas(desk):
    response = desk.post(TOPIC, json={"question": "What explains the result?"})
    assert response.status_code == 201
    return f"{BASE}/{response.json()['id']}"


def add_node(desk, base, kind="note", **fields):
    response = desk.post(f"{base}/nodes", json={"kind": kind, "x": 12, "y": 24, **fields})
    assert response.status_code == 201, response.text
    return response.json()["node"]["id"]


def add_edge(desk, base, source, target, kind="support"):
    response = desk.post(
        f"{base}/edges", json={"source_id": source, "target_id": target, "type": kind}
    )
    assert response.status_code == 201, response.text
    return response.json()["edge"]["id"]


def seed_paper(harness, paper_id="P"):
    now = harness.ctx.now_iso()
    item = Paper(
        paper_id,
        f"Original {paper_id}",
        paper_id.lower(),
        ABSTRACT,
        ("First", "Second", "Third", "Fourth"),
        "Original venue",
        None,
        "2025-10-01",
        now,
    )
    harness.ctx.store.papers.insert(item)
    return item
