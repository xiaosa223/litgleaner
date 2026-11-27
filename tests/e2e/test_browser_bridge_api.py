from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from litgleaner.adapters.fulltext.browser import BrowserFullText
from litgleaner.application import inbox, survey
from litgleaner.application.pipeline import has_due_acquire_work, run_due_acquire, run_stages
from litgleaner.application.stages.discover import resolve_record
from litgleaner.application.topics import pause_topic
from litgleaner.cli import app
from litgleaner.domain.paper import SourceRecord
from litgleaner.domain.survey import SurveyWork
from litgleaner.infra.browser_bridge import LocalBrowserBridge
from litgleaner.ports.store import FullTextState, JobSpec, TriageResult
from litgleaner.server.app import create_app
from litgleaner.server.security import MAX_UPLOAD_BYTES, LocalSecurity
from tests.e2e.conftest import paper
from tests.e2e.test_survey_server_cli import SurveySource
from tests.helpers.pdf import make_pdf

ORIGIN = "http://127.0.0.1:48139"
API = "/api/browser-bridge"
DOI = "10.1000/institutional-graph-signal-analysis"
TITLE = "Institutional Graph Signal Analysis"


@pytest.fixture
def bridge_api(harness, tmp_path):
    bridge = LocalBrowserBridge(tmp_path, min_interval_seconds=0)
    bridge.attach_service(ORIGIN, "instance")
    ctx = replace(
        harness.ctx,
        fulltext=(BrowserFullText(bridge, {"timeout_seconds": 5}),),
        browser_bridge=bridge,
    )
    called = []
    server = create_app(
        ctx, LocalSecurity(48139, "test"), None, wake_batch=lambda: called.append(1)
    )
    with (
        TestClient(server, base_url=ORIGIN) as page,
        TestClient(server, base_url=ORIGIN) as extension,
    ):
        page.get("/launch?token=test")
        pair = page.get(f"{API}/pair").json()
        csrf = {
            "Origin": ORIGIN,
            "X-CSRF-Token": page.get("/api/session").json()["csrf_token"],
        }
        bearer = {
            "Authorization": f"Bearer {pair['token']}",
            "Origin": "chrome-extension://imgeininacpcolkkkaiobbonmkhfambd",
        }
        yield ctx, bridge, page, extension, csrf, bearer, called


def _target(harness, ctx):
    harness.write_papers([paper(TITLE, 5)])
    item = inbox.add_identifier(ctx, DOI)
    assert item.paper_id
    return item.paper_id


def _poll(extension, bearer):
    response = extension.get(f"{API}/next", params={"wait": 2}, headers=bearer)
    assert response.status_code == 200
    return response.json()["task"]


def test_bridge_separates_extension_auth_from_page_session(bridge_api):
    _, _, page, extension, csrf, bearer, _ = bridge_api
    assert extension.get(f"{API}/pair", headers=bearer).status_code == 403
    assert extension.get(f"{API}/pair").status_code == 401
    assert page.get(f"{API}/next?wait=0").status_code == 401
    assert page.get(f"{API}/pair", headers={"Origin": "https://example.org"}).status_code == 403
    assert (
        extension.get(f"{API}/next", headers={**bearer, "Host": "evil.example"}).status_code == 400
    )
    assert extension.get(f"{API}/next", headers={**bearer, "Origin": ORIGIN}).status_code == 403
    assert page.post(f"{API}/focus").status_code == 403
    assert (
        page.put(
            f"{API}/settings",
            headers=csrf,
            json={"proxy_url_template": "http://proxy.example/{doi}"},
        ).status_code
        == 422
    )
    assert page.put(
        f"{API}/settings",
        headers=csrf,
        json={
            "proxy_url_template": "https://proxy.example/?url={url}",
            "wait_when_disconnected": True,
        },
    ).json()["wait_when_disconnected"]
    assert extension.get(f"{API}/next?wait=0", headers=bearer).json() == {
        "task": None,
        "focus": False,
    }
    assert page.post(f"{API}/focus", headers=csrf).json() == {"ok": True}
    assert extension.get(f"{API}/next?wait=0", headers=bearer).json()["focus"]
    headers = {**bearer, "Content-Length": str(MAX_UPLOAD_BYTES + 1)}
    assert extension.post(f"{API}/tasks/unknown/pdf", headers=headers).status_code == 413


def test_acquire_retry_uploads_and_runs_downstream(harness, bridge_api):
    ctx, _, page, extension, csrf, bearer, woken = bridge_api
    paper_id = _target(harness, ctx)
    run_stages(ctx, ("acquire",))
    assert ctx.store.papers.get_fulltext(paper_id).status == "unavailable"
    assert page.get(f"{API}/status").json()["missing_count"] == 1
    before = harness.llm_calls()
    assert page.post(f"{API}/retry-missing", headers=csrf).json() == {"queued": 1}
    assert woken == [1] and has_due_acquire_work(ctx)
    assert harness.llm_calls() == before
    extension.get(f"{API}/next?wait=0", headers=bearer)
    with ThreadPoolExecutor(1) as pool:
        running = pool.submit(run_due_acquire, ctx)
        task = _poll(extension, bearer)
        assert task["paper_id"] == paper_id
        assert task["target_url"] == f"https://doi.org/{DOI}"
        pdf = make_pdf([[TITLE, "Recognized graph signal analysis content"]])
        response = extension.post(f"{API}/tasks/{task['task_id']}/pdf", headers=bearer, content=pdf)
        assert response.json() == {"ok": True}
        assert [stage.name for stage in running.result(5).stages] == [
            "acquire",
            "parse",
            "extract",
            "assess",
            "score",
            "archive",
        ]
    state = ctx.store.papers.get_fulltext(paper_id)
    assert state.pdf_sha256 and state.provider == "browser"
    assert state.license_basis == "subscribed"
    assert page.get(f"{API}/status").json()["missing_count"] == 0


def test_bridge_attention_reschedules_and_wrong_pdf_is_rejected(harness, bridge_api):
    ctx, _, page, extension, _, bearer, _ = bridge_api
    paper_id = _target(harness, ctx)
    extension.get(f"{API}/next?wait=0", headers=bearer)
    with ThreadPoolExecutor(1) as pool:
        running = pool.submit(run_stages, ctx, ("acquire",))
        task = _poll(extension, bearer)
        response = extension.post(
            f"{API}/tasks/{task['task_id']}/result",
            headers=bearer,
            json={"status": "attention", "reason": "captcha"},
        )
        assert response.json() == {"ok": True}
        running.result(5)
        job = ctx.store.jobs.get(f"acquire:{paper_id}")
        assert job.status == "pending" and job.wait_source == "browser"
        assert page.get(f"{API}/status").json()["attention_reason"] == "captcha"
        harness.clock.advance(seconds=31)
        running = pool.submit(run_due_acquire, ctx)
        task = _poll(extension, bearer)
        response = extension.post(
            f"{API}/tasks/{task['task_id']}/pdf",
            headers=bearer,
            content=make_pdf([["Different Paper with an unrelated title"]]),
        )
        assert response.status_code == 422
        running.result(5)
    assert ctx.store.papers.get_fulltext(paper_id).status == "unavailable"


def test_missing_pdfs_filters_identifiers_topic_hash_and_inbox(harness, bridge_api):
    ctx, _, page, _, _, _, _ = bridge_api
    inbox_id = _target(harness, ctx)
    topic = next(iter(ctx.topics.values()))
    now = ctx.now_iso()
    records = (
        ("current", DOI + "-current", topic.topic_hash, True, None),
        ("old", DOI + "-old", "old-hash", True, None),
        ("irrelevant", DOI + "-irrelevant", topic.topic_hash, False, None),
        ("without-id", None, topic.topic_hash, True, None),
        ("already-has-pdf", DOI + "-has-pdf", topic.topic_hash, True, "sha256"),
    )
    ctx.store.papers.save_fulltext(FullTextState(inbox_id, "unavailable"), now)
    ids = {}
    for label, doi, topic_hash, relevant, sha256 in records:
        paper_id = resolve_record(ctx.store.papers, SourceRecord(title=label, doi=doi), now)
        ids[label] = paper_id
        ctx.store.judgments.save_triage(
            TriageResult(paper_id, topic.id, topic_hash, relevant, "reason", "v1", "fake"), now
        )
        ctx.store.papers.save_fulltext(FullTextState(paper_id, "failed", pdf_sha256=sha256), now)
    assert set(ctx.store.papers.papers_missing_pdf()) == {inbox_id, ids["current"]}
    assert ctx.store.papers.papers_missing_pdf(topic.id, topic_hash=topic.topic_hash) == (
        ids["current"],
    )
    pause_topic(ctx, topic.id)
    assert ctx.store.papers.papers_missing_pdf() == (inbox_id,)
    assert page.get(f"{API}/status").json()["missing_count"] == 1


def test_retry_cli_scopes_to_current_topic_and_reopens_live_survey_child(harness):
    ctx = harness.ctx
    paper_id = _target(harness, ctx)
    topic = next(iter(ctx.topics.values()))
    now = ctx.now_iso()
    ctx.store.papers.save_fulltext(FullTextState(paper_id, "failed"), now)
    ctx.store.judgments.save_triage(
        TriageResult(paper_id, topic.id, topic.topic_hash, True, "relevant", "v1", "fake"), now
    )
    source = SurveySource()
    source.records = (SourceRecord(title=TITLE, abstract="An alpha study.", doi=DOI),)
    survey_ctx = replace(ctx, sources={source.name: source})
    plan = survey.preview(survey_ctx, topic.id)
    run_id = survey.queue(survey_ctx, topic.id, plan.id).run_id
    work = SurveyWork(
        run_id=run_id,
        iteration=1,
        plan_id=plan.id,
        scope_id="scope",
        topic_id=topic.id,
        topic_hash=topic.topic_hash,
        started_at=now,
        paper_ids=(paper_id,),
        new_paper_ids=(),
        paper_sources={},
    )
    ctx.store.surveys.save_work(work)
    child_key = f"survey_child:{run_id}:1:acquire:acquire:{paper_id}"
    ctx.store.jobs.enqueue(
        JobSpec(
            child_key,
            "survey_child",
            {
                "paper_id": paper_id,
                "survey_run_id": run_id,
                "survey_iteration": 1,
            },
        ),
        now,
    )
    ctx.store.jobs.mark_dead(child_key, "download failed", now)
    runner = CliRunner()
    args = ["acquire", "retry", "--topic", topic.id, "--config", str(harness.root / "config")]
    assert runner.invoke(app, args).exit_code == 0
    assert ctx.store.jobs.get(child_key).status == "dead"
    result = runner.invoke(app, [*args, "--execute"])
    assert result.exit_code == 0, result.output
    assert ctx.store.jobs.get(child_key).status == "pending"
    assert ctx.store.jobs.get(f"acquire:{paper_id}").status == "pending"
    assert not has_due_acquire_work(ctx)
