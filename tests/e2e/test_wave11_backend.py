import hashlib
import json
from dataclasses import replace
from datetime import timedelta

import httpx
import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from litgleaner import bootstrap_args
from litgleaner.adapters.images.compat_image import FakeImageGenerator
from litgleaner.adapters.zotero.writer_local import ZoteroLocalLibrary
from litgleaner.application import audit, principle, public_review
from litgleaner.application.delivery_ops import resolve_delivery
from litgleaner.application.export import mine
from litgleaner.application.guide_input import document
from litgleaner.application.library import build_entry, find_paper
from litgleaner.application.library_sync import current_library, sync_read_states
from litgleaner.application.llm_gateway import Prompt, TaskRoute
from litgleaner.application.pipeline import run_interactive
from litgleaner.application.stages.publish import PublishStage
from litgleaner.cli import app as cli_app
from litgleaner.domain.digest import public_text
from litgleaner.domain.errors import InvalidRequest, PermanentError, TransientError
from litgleaner.domain.identity import Alias
from litgleaner.domain.paper import Paper
from litgleaner.domain.reading import NewAnnotation
from litgleaner.domain.rubric import ScoreResult
from litgleaner.infra.config import load_read_settings
from litgleaner.infra.storage_admin import run_gc
from litgleaner.ports.seed_library import SeedEntry
from litgleaner.ports.store import (
    Artifact,
    DigestItem,
    DigestRecord,
    FullTextState,
    NewAssessment,
    TriageResult,
)
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.contracts.test_zotero_local_writer import KEY, FakeZotero
from tests.e2e.conftest import paper

TOPIC = "alpha-topic"


def test_public_text_removes_untrusted_formatting_and_targets():
    assert public_text("<b>**Title**</b> @someone [paper](https://evil.invalid)") == "Title  paper"


def test_private_delivery_does_not_require_public_review(harness):
    record = DigestRecord("private", "private-route", TOPIC, "me", "private")
    harness.ctx.store.outputs.create_digest(record, (), harness.ctx.now_iso())
    PublishStage().process(harness.ctx, {"digest_id": record.id, "channel": "me"})
    assert harness.ctx.store.outputs.delivery_status(record.id, "me") == "sent"
    assert len(harness.publisher().sent) == 1
    assert public_review.list_reviews(harness.ctx) == []


@pytest.fixture
def client(harness):
    security = LocalSecurity(port=48123, launch_token="wave11-local-token")
    client = TestClient(
        create_app(harness.ctx, security, None, context_provider=lambda: harness.ctx),
        base_url="http://127.0.0.1:48123",
    )
    client.get("/launch", params={"token": "wave11-local-token"}, follow_redirects=False)
    token = client.get("/api/session").json()["csrf_token"]
    client.headers.update({"X-CSRF-Token": token, "Origin": "http://127.0.0.1:48123"})
    return client


def public_digest(harness, digest_id="public-digest"):
    topic = harness.ctx.topics[TOPIC].model_copy(update={"public": True})
    harness.ctx = replace(harness.ctx, topics={TOPIC: topic})
    record = DigestRecord(digest_id, "review-route", TOPIC, "web", digest_id)
    harness.ctx.store.outputs.create_digest(record, (), harness.ctx.now_iso())
    PublishStage().process(harness.ctx, {"digest_id": digest_id, "channel": "web"})
    return public_review.list_reviews(harness.ctx)[-1]


def test_public_review_enqueue_approve_once_and_reject(harness, client):
    record = public_digest(harness)
    assert not harness.publisher("web").sent
    assert harness.ctx.store.outputs.delivery_status(record["digest_id"], "web") == "pending_review"
    PublishStage().process(harness.ctx, {"digest_id": record["digest_id"], "channel": "web"})
    assert len(client.get("/api/public-reviews").json()) == 1
    response = client.post(f"/api/public-reviews/{record['id']}/approve")
    assert response.status_code == 200, response.text
    assert response.json()["status"] == "approved"
    client.post(f"/api/public-reviews/{record['id']}/approve")
    assert len(harness.publisher("web").sent) == 1
    assert harness.ctx.store.outputs.delivery_status(record["digest_id"], "web") == "sent"
    second = public_digest(harness, "reject-digest")
    assert client.post(f"/api/public-reviews/{second['id']}/reject").json()["status"] == "rejected"
    assert len(harness.publisher("web").sent) == 1


def test_public_topic_and_ambiguous_delivery_block_retries(harness):
    record = DigestRecord("blocked", "review-route", TOPIC, "web", "blocked")
    harness.ctx.store.outputs.create_digest(record, (), harness.ctx.now_iso())
    with pytest.raises(PermanentError):
        PublishStage().process(harness.ctx, {"digest_id": record.id, "channel": "web"})
    assert not public_review.list_reviews(harness.ctx)
    review = public_digest(harness)
    harness.publisher("web").fail_next.append(RuntimeError("after DATA"))
    with pytest.raises(RuntimeError):
        public_review.decide(harness.ctx, review["id"], True)
    with pytest.raises(InvalidRequest, match="未知"):
        public_review.decide(harness.ctx, review["id"], True)
    with pytest.raises(InvalidRequest):
        public_review.decide(harness.ctx, review["id"], False)
    resolve_delivery(harness.ctx, review["digest_id"], "web", resend=True)
    assert harness.ctx.store.outputs.delivery_status(review["digest_id"], "web") == "pending_review"
    assert public_review.decide(harness.ctx, review["id"], True)["status"] == "approved"


def test_safe_publisher_failure_can_be_approved_again(harness):
    review = public_digest(harness)
    harness.publisher("web").fail_next.append(TransientError("not sent"))
    with pytest.raises(TransientError):
        public_review.decide(harness.ctx, review["id"], True)
    assert public_review.decide(harness.ctx, review["id"], True)["status"] == "approved"


def test_audit_miss_append_only_http_and_cli(harness, client):
    response = client.post(
        f"/api/topics/{TOPIC}/audit/miss", json={"identifier": "10.1000/missing"}
    )
    assert response.status_code == 200, response.text
    item = response.json()
    assert item["reason"] == "not_discovered"
    assert set(item) == {"id", "topic_id", "identifier", "reason", "detail", "created_at"}
    client.post(f"/api/topics/{TOPIC}/audit/miss", json={"identifier": "10.1000/missing"})
    view = client.get(f"/api/topics/{TOPIC}/audit").json()
    assert len(view["miss_logs"]) == 2
    assert "topic_id" not in view["miss_logs"][0]
    assert view["coverage"] == {
        "surveyed": 0,
        "discovered": 0,
        "triaged_in": 0,
        "extracted": 0,
        "assessed": 0,
        "recommended": 0,
        "seed_total": 0,
        "seed_hits": 0,
        "missed_seeds": [],
    }
    result = CliRunner().invoke(
        cli_app, ["audit", "coverage", "--topic", TOPIC, "--config", str(harness.root / "config")]
    )
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["discovered"] == 0
    assert client.get("/api/topics/unknown/audit").status_code == 404


def test_audit_gate_undetermined_and_seed_recall(harness):
    ctx = harness.ctx
    topic = ctx.topics[TOPIC]
    rubric = ctx.rubrics[topic.rubric]
    gate = rubric.gates[0].dimension
    ctx.store.papers.insert(
        Paper("P", "A gate study", "a gate study", None, (), None, None, None, ctx.now_iso())
    )
    ctx.store.papers.add_aliases("P", (Alias("doi", "10.1000/seed"),))
    ctx.store.judgments.save_triage(
        TriageResult("P", TOPIC, topic.topic_hash, True, "yes", "v", "m"), ctx.now_iso()
    )
    assessment = NewAssessment(
        "P",
        TOPIC,
        topic.topic_hash,
        rubric.semantic_hash,
        "input",
        {dim.key: None for dim in rubric.dimensions},
        {},
        True,
        "m",
        "v",
    )
    ctx.store.judgments.insert_assessment(assessment, ctx.now_iso())
    identifier = ctx.store.judgments.unscored_assessments(
        TOPIC, rubric.semantic_hash, ctx.rubric_policy_hash(rubric)
    )[0]
    ctx.store.judgments.save_score(
        identifier,
        ctx.rubric_policy_hash(rubric),
        ScoreResult(0, rubric.fallback_tier, False, True, (gate,)),
        ctx.now_iso(),
    )
    assert audit.audit_gate_drops(ctx, TOPIC)[0]["undetermined"] == [gate]
    assert audit.audit_miss(ctx, TOPIC, "10.1000/seed")["reason"] == "missing_fulltext"
    ctx.store.papers.save_fulltext(FullTextState("P", "parsed", doc_key="doc/key"), ctx.now_iso())
    assert audit.audit_miss(ctx, TOPIC, "gate study")["reason"] == "gate_undetermined"
    seeded = topic.model_copy(
        update={"seeds": topic.seeds.model_copy(update={"dois": ("10.1000/seed", "10.1000/miss")})}
    )
    ctx = replace(ctx, topics={TOPIC: seeded})
    coverage = audit.audit_coverage(ctx, TOPIC)
    assert coverage["seed_hits"] == 1 and coverage["missed_seeds"] == ["10.1000/miss"]
    record = DigestRecord("selected", "route", TOPIC, "me", "selected")
    ctx.store.outputs.create_digest(record, (DigestItem("P", False, {}),), ctx.now_iso())
    assert audit.audit_miss(ctx, TOPIC, "10.1000/seed")["reason"] == "already_recommended"


def test_collection_seeds_are_counted_and_cli_review_is_available(harness):
    class Seeds:
        def read_collection(self, collection):
            assert collection == "anchors"
            return (SeedEntry("Missing seed", doi="10.1000/anchor"),)

    topic = harness.ctx.topics[TOPIC]
    topic = topic.model_copy(
        update={"seeds": topic.seeds.model_copy(update={"collection": "anchors"})}
    )
    ctx = replace(harness.ctx, topics={TOPIC: topic}, seed_reader=Seeds())
    assert audit.audit_coverage(ctx, TOPIC)["missed_seeds"] == ["10.1000/anchor"]
    result = CliRunner().invoke(
        cli_app, ["public-review", "list", "--config", str(harness.root / "config")]
    )
    assert result.exit_code == 0 and json.loads(result.output) == []


def test_principle_gif_retention_uses_its_own_policy(harness):
    harness.run()
    ctx = harness.ctx
    ctx.store.papers.insert(Paper("P", "Paper", "paper", None, (), None, None, None, ctx.now_iso()))
    ctx.store.papers.save_fulltext(FullTextState("P", "parsed", doc_key="doc/body"), ctx.now_iso())
    content, key = b"GIF89a-expired", "principle/P/plan.gif"
    ctx.blobs.put(key, content)
    ctx.store.papers.add_artifact(
        Artifact(
            hashlib.sha256(content).hexdigest(),
            "principle_gif",
            key,
            len(content),
            "principle",
            "open",
        ),
        ctx.now_iso(),
    )
    settings = load_read_settings(harness.root / "config")
    report = run_gc(settings, ctx.blobs, now=ctx.clock() + timedelta(days=31), dry_run=False)
    assert key in {item.key for item in report.deleted}
    assert not ctx.blobs.exists(key)


def test_library_settings_authorize_and_context_refresh(harness, client, monkeypatch):
    remote, keys = FakeZotero(), {}

    def save_key(value):
        keys["key"] = value
        return harness.root / "local-api.key"

    monkeypatch.setattr(bootstrap_args, "_local_key", lambda: keys.get("key"))
    monkeypatch.setattr(bootstrap_args, "_save_local_key", save_key)
    monkeypatch.setattr(
        bootstrap_args,
        "_local_writer",
        lambda options: ZoteroLocalLibrary(
            options, api_key=keys.get("key"), transport=httpx.MockTransport(remote)
        ),
    )
    harness.rebuild()
    assert not client.get("/api/settings/zotero").json()["configured"]
    response = client.put(
        "/api/settings/zotero", json={"enabled": True, "collection": "Read papers"}
    )
    assert response.status_code == 200, response.text
    assert response.json() == {
        "configured": True,
        "enabled": True,
        "running": True,
        "authorized": False,
        "collection": "Read papers",
        "attach_pdf": True,
        "detail": None,
    }
    assert current_library(harness.ctx).collection_name == "Read papers"
    assert client.post("/api/settings/zotero/authorize").json()["authorized"]
    assert keys["key"] == KEY
    assert not client.put("/api/settings/zotero", json={"enabled": False}).json()["enabled"]
    assert current_library(harness.ctx) is None


def prepare_principle(harness):
    harness.write_papers([paper("Mechanism", 5)])
    harness.run()
    pid = find_paper(harness.ctx, "10.1000/mechanism")
    doc = document(harness.ctx, pid)
    route = harness.ctx.llm.routes["assess"]
    route.llm.overrides["principle"] = {
        "title": "Mechanism",
        "summary": "A mechanism",
        "steps": [
            {
                "step_index": index,
                "title": "Step",
                "caption": "Transform",
                "formula": None,
                "values": [],
                "quote": doc.blocks[0].text if index == 1 else "not a real quote",
                "page": doc.blocks[0].page,
                "image_prompt": f"frame {index}",
            }
            for index in range(1, 4)
        ],
    }
    harness.ctx.llm.routes["principle"] = TaskRoute(
        route.llm, route.model, Prompt("principle", "Explain")
    )
    harness.ctx = replace(harness.ctx, images=FakeImageGenerator())
    return pid


def test_principle_opt_in_plan_quote_verification_and_cache(harness, client):
    pid = prepare_principle(harness)
    preview = client.get(f"/api/papers/{pid}/principle").json()
    assert not preview["enabled"] and preview["cached"] is None
    body = {"plan_hash": preview["plan_hash"], "mode": "code"}
    assert client.post(f"/api/papers/{pid}/principle", json=body).status_code == 422
    assert client.put("/api/settings/principle", json={"enabled": True}).json() == {"enabled": True}
    response = client.post(f"/api/papers/{pid}/principle", json=body)
    assert response.status_code == 202, response.text
    assert response.json()["jobs"]["code"] == "queued"
    assert harness.llm_calls("principle") == 0
    assert client.post(f"/api/papers/{pid}/principle", json=body).json() == response.json()
    run_interactive(harness.ctx)
    cached = client.get(f"/api/papers/{pid}/principle").json()["cached"]
    assert cached["steps"][0]["verified"] and not cached["steps"][1]["verified"]
    assert (cached["steps"][1]["quote"], cached["steps"][1]["page"]) == ("", None)
    assert "image_prompt" not in cached["steps"][0]
    assert (
        client.post(f"/api/papers/{pid}/principle", json=body).json()["cached"]["id"]
        == cached["id"]
    )
    assert harness.llm_calls("principle") == 1
    assert (
        client.post(f"/api/papers/{pid}/principle", json={**body, "plan_hash": "stale"}).status_code
        == 422
    )
    gif = client.post(f"/api/papers/{pid}/principle", json={**body, "mode": "image_gif"})
    assert gif.status_code == 202, gif.text
    run_interactive(harness.ctx)
    gif_url = client.get(f"/api/papers/{pid}/principle").json()["cached"]["gif_url"]
    assert gif_url.endswith("/principle/gif")
    assert client.get(gif_url).content.startswith(b"GIF89a")
    assert harness.llm_calls("principle") == 4
    assert all("principle" not in entry.name for entry in mine(harness.ctx))
    assert (harness.root / "config" / "app.local.yaml").is_file()
    harness.rebuild()
    assert principle.enabled(harness.ctx)


def test_principle_requires_configured_route(harness, client):
    pid = prepare_principle(harness)
    harness.ctx.llm.routes.pop("principle")
    client.put("/api/settings/principle", json={"enabled": True})
    response = client.post(
        f"/api/papers/{pid}/principle", json={"plan_hash": "missing", "mode": "code"}
    )
    assert response.status_code == 409
    assert response.json()["task"] == "principle"


def test_library_entry_includes_annotations_and_read_sync_preserves_abandoned(harness):
    pid = prepare_principle(harness)
    ctx = harness.ctx
    ctx.store.reader.add_annotation(
        NewAnnotation(pid, "note", 0, None, "original", "my <note>"), ctx.now_iso()
    )
    assert "my &lt;note&gt;" in build_entry(ctx, pid).note_html

    class ReadLibrary:
        name = "read-library"

        def read_identifiers(self):
            return ("10.1000/mechanism",)

    ctx = replace(ctx, library=ReadLibrary(), local_settings=None)
    ctx.store.reader.set_state(pid, "abandoned", None, ctx.now_iso())
    assert sync_read_states(ctx) == 0
    ctx.store.reader.set_state(pid, "reading", {"page": 2}, ctx.now_iso())
    assert sync_read_states(ctx) == 1
    assert ctx.store.reader.get_state(pid).status == "read"
    assert ctx.store.reader.get_state(pid).position == {"page": 2}
