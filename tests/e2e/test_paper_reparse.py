from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from litgleaner.application.documents import parse_job_key
from litgleaner.infra.config import load_config
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from litgleaner.service import Service
from tests.e2e.conftest import paper


@pytest.fixture
def reparse_client(harness):
    harness.write_papers(
        [paper("Top Paper", 5), paper("Another Paper", 4), paper("NoPDF Paper", 4)]
    )
    assert harness.run().ok
    security = LocalSecurity(port=48123)
    wake = Mock()
    client = TestClient(
        create_app(harness.ctx, security, None, wake_batch=wake),
        base_url="http://127.0.0.1:48123",
    )
    client.get(security.launch_url, follow_redirects=False)
    client.headers["X-CSRF-Token"] = client.get("/api/session").json()["csrf_token"]
    return client, wake


def test_reparse_rejects_missing_paper_and_pdf(reparse_client):
    client, wake = reparse_client
    assert client.post("/api/papers/missing/reparse").status_code == 404
    items = client.get("/api/inbox").json()["recommended"]
    paper_id = next(item["paper_id"] for item in items if not item["has_pdf"])
    response = client.post(f"/api/papers/{paper_id}/reparse")
    assert response.status_code == 422
    assert response.json()["code"] == "invalid_request"
    wake.assert_not_called()


def test_reparse_is_csrf_protected(reparse_client):
    client, wake = reparse_client
    del client.headers["X-CSRF-Token"]
    assert client.post("/api/papers/missing/reparse").status_code == 403
    wake.assert_not_called()


def test_reparse_reopens_one_job_and_is_idempotent(harness, reparse_client):
    client, wake = reparse_client
    item = next(item for item in client.get("/api/inbox").json()["recommended"] if item["has_pdf"])
    paper_id = item["paper_id"]
    key = parse_job_key(harness.ctx, harness.ctx.store.papers.get_fulltext(paper_id))
    assert harness.ctx.store.jobs.get(key).status == "done"
    response = client.post(f"/api/papers/{paper_id}/reparse")
    assert response.status_code == 202
    assert response.json() == {"paper_id": paper_id, "queued": True, "already_queued": False}
    pending = harness.ctx.store.jobs.get(key)
    assert pending.status == "pending"
    assert harness.ctx.store.papers.get_fulltext(paper_id).status == "available"
    again = client.post(f"/api/papers/{paper_id}/reparse")
    assert again.status_code == 202
    assert again.json() == {"paper_id": paper_id, "queued": False, "already_queued": True}
    assert harness.ctx.store.jobs.get(key) == pending
    assert len(harness.ctx.store.jobs.due("parse", harness.ctx.now_iso())) == 1
    assert wake.call_count == 2
    calls = harness.llm_calls()
    running = Service(load_config(harness.root / "config"), harness.ctx, static_dir=None)
    running._run_batch_if_due()
    assert harness.ctx.store.papers.get_fulltext(paper_id).status == "parsed"
    assert harness.ctx.store.jobs.get(key).status == "done"
    assert harness.llm_calls() == calls


@pytest.mark.parametrize("status", ["dead", "absent", "pending"])
def test_reparse_handles_existing_job_states(harness, reparse_client, status, monkeypatch):
    client, _ = reparse_client
    paper_id = client.get("/api/inbox").json()["recommended"][0]["paper_id"]
    key = parse_job_key(harness.ctx, harness.ctx.store.papers.get_fulltext(paper_id))
    now = harness.ctx.now_iso()
    if status == "dead":
        harness.ctx.store.jobs.mark_dead(key, "parse failed", now)
    elif status == "pending":
        harness.ctx.store.jobs.reopen(key, now)
        harness.ctx.store.jobs.mark_retry(key, "temporary", "2099-01-01T00:00:00+00:00", now)
    else:
        monkeypatch.setattr(type(harness.ctx.parser), "parser_id", "fake_parser@2")
        key = parse_job_key(harness.ctx, harness.ctx.store.papers.get_fulltext(paper_id))
    before = harness.ctx.store.jobs.get(key)
    response = client.post(f"/api/papers/{paper_id}/reparse")
    assert response.status_code == 202
    assert response.json()["already_queued"] == (status == "pending")
    after = harness.ctx.store.jobs.get(key)
    assert after.status == "pending"
    if status == "pending":
        assert after == before
        assert harness.ctx.store.jobs.due("parse", now) == ()
    else:
        assert after.attempts == 0 and after.last_error is None


def test_reparse_works_without_wake_callback(harness, reparse_client):
    authenticated, _ = reparse_client
    paper_id = authenticated.get("/api/inbox").json()["recommended"][0]["paper_id"]
    security = LocalSecurity(port=48123)
    client = TestClient(create_app(harness.ctx, security, None), base_url="http://127.0.0.1:48123")
    client.get(security.launch_url, follow_redirects=False)
    csrf = client.get("/api/session").json()["csrf_token"]
    response = client.post(f"/api/papers/{paper_id}/reparse", headers={"X-CSRF-Token": csrf})
    assert response.status_code == 202 and response.json()["queued"]
