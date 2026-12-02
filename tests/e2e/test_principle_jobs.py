from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from litgleaner.application.pipeline import run_interactive
from litgleaner.application.stale import report
from tests.e2e.test_wave11_backend import client as principle_client
from tests.e2e.test_wave11_backend import prepare_principle

__all__ = ["principle_client"]


def test_principle_cancellation_and_stale(harness, principle_client):
    client = principle_client
    paper_id = prepare_principle(harness)
    path = f"/api/papers/{paper_id}/principle"
    client.put("/api/settings/principle", json={"enabled": True})
    body = {"plan_hash": client.get(path).json()["plan_hash"], "mode": "code"}
    client.post(path, json=body)
    for _ in range(2):
        assert client.post(f"{path}/cancel", json=body).json()["jobs"]["code"] == "cancelled"
    run_interactive(harness.ctx)
    assert harness.llm_calls("principle") == 0
    client.post(path, json=body)
    run_interactive(harness.ctx)
    assert {item.status for item in report(harness.ctx).items if item.kind == "principle"} == {
        "current"
    }
    ctx = replace(harness.ctx, settings=replace(harness.ctx.settings, reading_language="en"))
    assert {item.status for item in report(ctx).items if item.kind == "principle"} == {"stale"}


def test_gif_budget_checked_before_queuing(harness, principle_client):
    client = principle_client
    paper_id = prepare_principle(harness)
    harness.ctx.images.frame_cost_usd = 10.0
    path = f"/api/papers/{paper_id}/principle"
    client.put("/api/settings/principle", json={"enabled": True})
    body = {"plan_hash": client.get(path).json()["plan_hash"], "mode": "image_gif"}
    response = client.post(path, json=body)
    assert response.status_code == 402
    assert response.json()["code"] == "budget_exceeded"
    assert harness.llm_calls("principle") == 0


def test_principle_gif_cost_and_reconfirmation_after_cleanup(harness, principle_client):
    client = principle_client
    paper_id = prepare_principle(harness)
    harness.ctx.images.frame_cost_usd = 0.01
    prior_paper_cost = harness.ctx.store.runs.llm_cost_for_paper(paper_id)
    path = f"/api/papers/{paper_id}/principle"
    client.put("/api/settings/principle", json={"enabled": True})
    fingerprint = client.get(path).json()["plan_hash"]
    body = {"plan_hash": fingerprint, "mode": "image_gif"}
    with ThreadPoolExecutor(4) as pool:
        assert (
            list(pool.map(lambda _: client.post(path, json=body).status_code, range(4)))
            == [202] * 4
        )
    assert run_interactive(harness.ctx).ok
    state = client.get(path).json()
    assert state["jobs"]["image_gif"] == "ready"
    assert state["estimated_image_cost_usd"] == pytest.approx(0.03)
    text_cost = state["estimated_cost_usd"]
    assert harness.ctx.store.runs.llm_cost_for_paper(paper_id) == pytest.approx(
        prior_paper_cost + text_cost + 0.03
    )
    assert harness.ctx.store.runs.llm_cost_since("2020-01-01T00:00:00Z", task="principle") == (
        pytest.approx(text_cost + 0.03)
    )
    assert client.post(path, json=body).status_code == 200
    assert harness.llm_calls("principle") == 4

    harness.ctx.blobs.delete(f"principle/{paper_id}/{fingerprint}.gif")
    assert client.get(f"{path}/gif").status_code == 404
    assert client.get(path).json()["results"]["image_gif"] is None
    assert client.post(path, json=body).status_code == 202
    assert run_interactive(harness.ctx).ok
    assert client.get(f"{path}/gif").status_code == 200
    assert harness.llm_calls("principle") == 7
