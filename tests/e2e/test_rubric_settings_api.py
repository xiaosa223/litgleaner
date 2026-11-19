import json
from dataclasses import replace

import pytest
import yaml
from fastapi.testclient import TestClient

from litgleaner.application.stages.archive import assessment_entries
from litgleaner.domain.rubric import BibliometricsConfig
from litgleaner.infra.config import load_config
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from litgleaner.service_models import ModelRuntime
from tests.e2e.conftest import Harness, paper
from tests.e2e.test_change_scenarios import add_topic
from tests.e2e.test_model_settings import MemorySecrets

TOPIC = "alpha-topic"
RUBRIC = f"/api/topics/{TOPIC}/rubric"
CATALOG = "/api/rubrics/catalog"
VENUES = "/api/settings/venues"


def _client(harness: Harness, *, writable=True, assess=True) -> TestClient:
    config = load_config(harness.root / "config")
    ctx = harness.ctx
    if not assess:
        gateway = replace(
            ctx.llm, routes={k: v for k, v in ctx.llm.routes.items() if k != "assess"}
        )
        ctx = replace(ctx, llm=gateway)
    runtime = ModelRuntime(config, ctx, MemorySecrets())
    app = create_app(
        ctx,
        LocalSecurity(48153, launch_token="rubric-test"),
        None,
        context_provider=runtime.snapshot,
        rubric_settings=runtime.rubric_settings if writable else None,
    )
    return TestClient(app, base_url="http://127.0.0.1:48153")


def _authenticate(client: TestClient) -> None:
    client.get("/launch", params={"token": "rubric-test"})
    client.headers["X-CSRF-Token"] = client.get("/api/session").json()["csrf_token"]


def _body(client: TestClient) -> dict:
    rubric = client.get(RUBRIC).json()["rubric"]
    picked = {
        key: rubric[key] for key in ("dimensions", "gates", "tiers", "provisional", "exclusions")
    }
    return {
        **picked,
        "levels_max": rubric["levels"]["max"],
        "bibliometrics": rubric["bibliometrics"] or BibliometricsConfig().model_dump(mode="json"),
    }


@pytest.fixture
def scored(harness: Harness):
    add_topic(harness, "other")
    harness.rebuild()
    harness.write_papers([paper("Scored paper", 3, venue="Example")])
    assert harness.run().ok
    return harness


def test_catalog_and_settings_routes_are_guarded(scored):
    with _client(scored, writable=False) as client:
        assert client.get(CATALOG).status_code == 401
        assert client.get(VENUES).status_code == 401
        _authenticate(client)
        catalog = client.get(CATALOG).json()
        assert set(catalog) == {"dimension_pool", "presets", "venue_count"}
        assert len(catalog["dimension_pool"]) == 10 and catalog["venue_count"] == 0
        assert [preset["id"] for preset in catalog["presets"]] == [
            "default",
            "survey_foundations",
            "engineering_repro",
            "cross_domain",
        ]
        assert client.get(RUBRIC).json()["shared_with"] == ["other"]
        assert client.get("/api/topics/missing/rubric").status_code == 404
        assert client.get(VENUES).json() == {"total": 0, "entries": []}
        body = _body(client)
        assert client.put(RUBRIC, json=body).status_code == 422
        del client.headers["X-CSRF-Token"]
        assert client.put(RUBRIC, json=body).status_code == 403
        assert client.post(f"{RUBRIC}/reassess", json={}).status_code == 403
        assert client.post(f"{VENUES}/import", json={}).status_code == 403


def test_policy_update_forks_default_and_rescores_without_model(scored):
    config_dir = scored.root / "config"
    default = config_dir / "rubrics/default.json"
    original = default.read_bytes()
    calls = scored.llm_calls()
    with _client(scored) as client:
        _authenticate(client)
        body = _body(client)
        body["dimensions"][0]["weight"] -= 5
        body["dimensions"][1]["weight"] += 5
        response = client.put(RUBRIC, json=body)
        assert response.status_code == 200, response.text
        saved = response.json()
        assert not saved["semantic_changed"] and saved["policy_changed"] and saved["rescored"] == 1
        assert saved["view"]["rubric"]["id"] == TOPIC
        assert saved["view"]["shared_with"] == [] and saved["view"]["reassess"]["papers"] == 0
        assert client.get("/api/topics/other/rubric").json()["rubric"]["id"] == "default"
        body["tiers"] = [tier for tier in body["tiers"] if tier["key"] != "must_read"]
        invalid = client.put(RUBRIC, json=body)
        assert invalid.status_code == 422 and "must_read" in invalid.json()["detail"]
    loaded = load_config(config_dir)
    assert loaded.topics[TOPIC].rubric == TOPIC and default.read_bytes() == original
    assert (config_dir / "topics" / f"{TOPIC}.yaml.bak").is_file()
    assert scored.llm_calls() == calls and not scored.ctx.store.jobs.due(
        "assess", scored.ctx.now_iso()
    )


def test_unchanged_save_keeps_shared_rubric_and_does_not_write_files(scored):
    config = scored.root / "config"
    topic = config / "topics" / f"{TOPIC}.yaml"
    previous = topic.read_bytes()
    with _client(scored) as client:
        _authenticate(client)
        current = client.get(RUBRIC).json()
        response = client.put(RUBRIC, json=_body(client))
        assert response.status_code == 200, response.text
        assert response.json() == {
            "view": current,
            "semantic_changed": False,
            "policy_changed": False,
            "rescored": 0,
        }
    assert topic.read_bytes() == previous
    assert not topic.with_suffix(".yaml.bak").exists()
    assert not (config / "rubrics" / f"{TOPIC}.json").exists()


def test_semantic_change_only_previews_paid_work_and_requires_explicit_queue(scored):
    calls = scored.llm_calls()
    with _client(scored, assess=False) as client:
        _authenticate(client)
        body = _body(client)
        body["exclusions"] = [
            {"key": "exclude", "label": "Exclude", "condition": "Is out of scope"}
        ]
        response = client.put(RUBRIC, json=body)
        assert response.status_code == 200, response.text
        saved = response.json()
        assert saved["semantic_changed"] and not saved["policy_changed"] and saved["rescored"] == 0
        assert saved["view"]["rubric"]["schema_version"] == 2
        assert saved["view"]["reassess"] == {"papers": 1, "estimated_usd": pytest.approx(0.001)}
        blocked = client.post(f"{RUBRIC}/reassess", json={})
        assert blocked.status_code == 409 and blocked.json()["task"] == "assess"
    assert not scored.ctx.store.jobs.due("assess", scored.ctx.now_iso())
    scored.rebuild()
    assert scored.run(only="assess").ok and scored.llm_calls() == calls
    with _client(scored) as client:
        _authenticate(client)
        assert client.post(f"{RUBRIC}/reassess", json={}).json() == {"queued": 1}
        assert client.post(f"{RUBRIC}/reassess", json={}).json() == {"queued": 0}
    assert scored.llm_calls() == calls
    assert scored.run(only="assess").ok and scored.llm_calls("assess") == 2


def test_import_reloads_effective_scores_and_reports_only_local_work(scored):
    calls = scored.llm_calls()
    with _client(scored) as client:
        _authenticate(client)
        body = _body(client)
        body["dimensions"][0]["weight"] -= 20
        body["bibliometrics"]["venue_impact"].update(enabled=True, weight=20)
        saved = client.put(RUBRIC, json=body).json()
        assert saved["rescored"] == 1 and saved["policy_changed"] and not saved["semantic_changed"]
        csv = {"csv_text": "name,impact_factor\nExample,12", "mode": "merge"}
        imported = client.post(f"{VENUES}/import", json=csv)
        assert imported.status_code == 200, imported.text
        venue = {
            "name": "Example",
            "issn": None,
            "tier": None,
            "impact_factor": 12,
            "aliases": [],
            "publisher": None,
            "indexes": [],
            "metrics": [],
        }
        assert imported.json() == {
            "imported": 1,
            "total": 1,
            "rescored": 1,
            "view": {"total": 1, "entries": [venue]},
        }
        assert _archive_score(scored) == 68
        assert client.post(f"{VENUES}/import", json=csv).json()["rescored"] == 0
        tsv = {"csv_text": "会议\t分区\nAnother\tQ1", "mode": "merge"}
        assert client.post(f"{VENUES}/import", json=tsv).json()["total"] == 2
        assert client.get(CATALOG).json()["venue_count"] == 2
        tsv["mode"] = "replace"
        replaced = client.post(f"{VENUES}/import", json=tsv).json()
        assert replaced["total"] == replaced["rescored"] == 1
        assert client.get(VENUES).json() == replaced["view"]
        assert _archive_score(scored) == 60
    path = scored.root / "config/journals/venues.yaml"
    assert yaml.safe_load(path.read_text())["issns"] == []
    assert len(yaml.safe_load(path.with_suffix(".yaml.bak").read_text())["entries"]) == 2
    ctx = scored.rebuild()
    assert ctx.venue_catalog.entries[0].name == "Another"
    paper_id = ctx.store.judgments.papers_with_scores()[0]
    assert (
        assessment_entries(ctx, paper_id)[TOPIC]["stale"] is False and scored.llm_calls() == calls
    )


def test_allowed_venue_tiers_rescore_on_catalog_update_without_model_work(scored):
    calls = scored.llm_calls()
    paper_id = scored.ctx.store.judgments.papers_with_scores()[0]
    with _client(scored) as client:
        _authenticate(client)
        body = _body(client)
        body["bibliometrics"]["venue_impact"]["allowed_tiers"] = ["Q1", "CCF-A"]
        saved = client.put(RUBRIC, json=body)
        assert saved.status_code == 200 and saved.json()["rescored"] == 1
        assert saved.json()["policy_changed"] and not saved.json()["semantic_changed"]
        for tier, expected in (("Q3", "drop"), ("Q1", "digest")):
            payload = {"csv_text": f"name,tier\nExample,{tier}", "mode": "merge"}
            imported = client.post(f"{VENUES}/import", json=payload)
            assert imported.status_code == 200 and imported.json()["rescored"] == 1
            current = assessment_entries(scored.rebuild(), paper_id)[TOPIC]
            assert current["tier"] == expected and not current["stale"]
    assert scored.llm_calls() == calls


def _archive_score(harness: Harness) -> int:
    record = json.loads(harness.archive_files()[0].read_text())
    return record["assessments"][TOPIC]["score"]
