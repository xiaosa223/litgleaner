"""逐篇进度、提供方等待和重试的真实队列 HTTP 合同。"""

from dataclasses import replace

from sqlalchemy import event

from litgleaner.adapters.parsers.pdf_text import PdfTextParser
from litgleaner.application.pipeline import run_on_demand
from litgleaner.application.survey_ingest import prepare
from litgleaner.domain.errors import WaitingForWork
from litgleaner.domain.paper import SourceRecord
from litgleaner.domain.venues import VenueCatalog, VenueEntry
from litgleaner.ports.store import FullTextState, JobSpec
from tests.e2e.test_survey_server_cli import BASE, _confirm, _preview, survey_ui
from tests.helpers.pdf import make_pdf

__all__ = ["survey_ui"]


class WaitingProvider:
    name = "campus"

    def fetch(self, request):
        raise WaitingForWork("请在浏览器完成学校登录", retry_after_seconds=300)


def _waiting_run(survey_ui):
    harness, _, client, csrf = survey_ui
    harness.ctx = replace(harness.ctx, fulltext=(WaitingProvider(),))
    plan = _preview(client, csrf)
    run_id = _confirm(client, csrf, plan["id"]).json()["run_id"]
    run_on_demand(harness.ctx)
    return harness, client, csrf, run_id


def test_uncollected_progress_exposes_empty_paper_fulltext_and_attention(survey_ui):
    harness, _, client, csrf = survey_ui
    plan = _preview(client, csrf)
    progress = _confirm(client, csrf, plan["id"]).json()["progress"]
    assert progress["papers"] == []
    assert progress["fulltext"] == []
    assert progress["attention"] == []
    assert harness.llm_calls() == 0


def test_provider_wait_is_visible_in_paper_and_attention_without_new_model_calls(survey_ui):
    harness, client, _, run_id = _waiting_run(survey_ui)
    calls = harness.llm_calls()
    progress = client.get(f"{BASE}/runs/{run_id}").json()["progress"]
    assert len(progress["papers"]) == len(progress["attention"]) == 1
    paper = progress["papers"][0]
    assert set(paper) == {
        "paper_id",
        "title",
        "stage",
        "state",
        "note",
        "fulltext_source",
        "score",
        "pdf_missing",
        "venue",
        "issn",
        "publication",
    }
    assert paper["title"] == "Alpha methods"
    assert paper["stage"] == "acquire" and paper["state"] == "waiting"
    assert "学校登录" in paper["note"]
    assert paper["fulltext_source"] is None and paper["score"] is None
    assert paper["pdf_missing"] is False
    attention = progress["attention"][0]
    assert attention["provider"] == "campus"
    assert attention["paper_id"] == paper["paper_id"]
    assert attention["message"] == "请在浏览器完成学校登录"
    acquire = next(
        j for j in harness.ctx.store.jobs.list_by_prefix(f"survey_child:{run_id}:1:acquire:")
    )
    assert acquire.wait_source == "campus"
    assert acquire.last_error == "WaitingForWork: 请在浏览器完成学校登录"
    assert attention["since"] == harness.ctx.now_iso()
    assert not harness.ctx.activity.snapshot()
    assert harness.llm_calls() == calls


def test_retry_waiting_is_immediately_due_idempotent_and_requires_csrf(survey_ui):
    harness, client, csrf, run_id = _waiting_run(survey_ui)
    jobs = harness.ctx.store.jobs
    prefix = f"survey_child:{run_id}:1:acquire:"
    assert not any(
        job.key.startswith(prefix) for job in jobs.due("survey_child", harness.ctx.now_iso())
    )
    endpoint = f"{BASE}/runs/{run_id}/retry-waiting"
    calls = harness.llm_calls()
    assert client.post(endpoint).status_code == 403
    assert client.post(endpoint, headers=csrf).json() == {"retried": 1}
    due = jobs.due("survey_child", harness.ctx.now_iso())
    assert sum(job.key.startswith(prefix) for job in due) == 1
    assert client.post(endpoint, headers=csrf).json() == {"retried": 0}
    assert harness.llm_calls() == calls


def test_retry_waiting_rejects_unknown_run_and_other_topic(survey_ui):
    harness, client, csrf, run_id = _waiting_run(survey_ui)
    other = harness.ctx.topics["alpha-topic"].model_copy(update={"id": "other-topic"})
    harness.ctx = replace(harness.ctx, topics={**harness.ctx.topics, other.id: other})
    endpoint = f"/api/topics/other-topic/survey/runs/{run_id}/retry-waiting"
    assert client.post(endpoint, headers=csrf).status_code == 404
    assert client.post(f"{BASE}/runs/missing/retry-waiting", headers=csrf).status_code == 404
    assert not harness.ctx.store.jobs.due("survey_child", harness.ctx.now_iso())


def _prepared_run(survey_ui, count):
    harness, source, client, csrf = survey_ui
    source.records = tuple(
        SourceRecord(title=f"Alpha study {index}", abstract="alpha", doi=f"10.1000/{index}")
        for index in range(count)
    )
    plan = _preview(client, csrf)
    run_id = _confirm(client, csrf, plan["id"]).json()["run_id"]
    saved = harness.ctx.store.surveys.preview(plan["id"])
    work = prepare(harness.ctx, saved, run_id, 1)
    return work


def test_fulltext_counts_exclude_unattempted_and_waiting_candidates(survey_ui):
    harness, _, client, _ = survey_ui
    work = _prepared_run(survey_ui, 4)
    available, missing, waiting, unattempted = work.paper_ids
    harness.ctx.store.papers.save_fulltext(
        FullTextState(available, "available", pdf_sha256="pdf", provider="campus"),
        harness.ctx.now_iso(),
    )
    harness.ctx.store.papers.save_fulltext(
        FullTextState(missing, "unavailable"), harness.ctx.now_iso()
    )
    key = f"survey_child:{work.run_id}:1:acquire:{waiting}"
    jobs = harness.ctx.store.jobs
    jobs.enqueue(JobSpec(key, "survey_child", {"paper_id": waiting}), harness.ctx.now_iso())
    jobs.postpone(
        key,
        "WaitingForWork: 完成学校登录",
        "2026-12-01T00:00:00+00:00",
        harness.ctx.now_iso(),
        wait_source="campus",
    )
    progress = client.get(f"{BASE}/runs/{work.run_id}").json()["progress"]
    counts = {item["provider"]: item["count"] for item in progress["fulltext"]}
    assert counts == {"campus": 1, "missing": 1}
    rows = {item["paper_id"]: item for item in progress["papers"]}
    assert rows[available]["fulltext_source"] == "campus"
    assert rows[missing]["fulltext_source"] is None
    assert rows[waiting]["state"] == "waiting"
    assert {paper_id: row["pdf_missing"] for paper_id, row in rows.items()} == {
        available: False,
        missing: True,
        waiting: False,
        unattempted: False,
    }


def test_survey_candidate_pdf_is_attached_and_parsed_without_a_duplicate(survey_ui):
    harness, _, client, csrf = survey_ui
    harness.ctx = replace(harness.ctx, parser=PdfTextParser())
    work = _prepared_run(survey_ui, 1)
    (paper_id,) = work.paper_ids
    harness.ctx.store.papers.save_fulltext(
        FullTextState(paper_id, "unavailable"), harness.ctx.now_iso()
    )
    progress_url = f"{BASE}/runs/{work.run_id}"
    (row,) = client.get(progress_url).json()["progress"]["papers"]
    assert row["paper_id"] == paper_id and row["pdf_missing"]
    paper_url = f"/api/papers/{paper_id}"
    assert client.get(paper_url).json()["doi"] == "10.1000/0"
    reference_text = "We compared two measurement methods using the same test data."
    pdf = make_pdf([["Alpha study 0", "DOI: 10.1000/0", reference_text]])
    response = client.post(
        "/api/inbox/files",
        params={"paper_id": paper_id, "browser_doi": "10.1000/0"},
        content=pdf,
        headers={**csrf, "Content-Type": "application/pdf"},
    )
    assert response.status_code == 200 and response.json()["paper_id"] == paper_id
    assert client.get(f"{paper_url}/pdf").content == pdf
    (after,) = client.get(progress_url).json()["progress"]["papers"]
    assert not after["pdf_missing"] and after["fulltext_source"] == "browser"
    run_on_demand(harness.ctx)
    assert reference_text in client.get(f"{paper_url}/document").text
    assert harness.ctx.store.stats()["paper"] == 1


def test_progress_query_count_is_constant_as_candidates_grow(survey_ui):
    harness, _, client, _ = survey_ui
    engine = harness.ctx.store._db._engine
    counts, statements = [], []

    def count_statement(**values):
        statements.append(values["statement"])

    for count in (1, 20):
        work = _prepared_run(survey_ui, count)
        statements.clear()
        event.listen(engine, "before_cursor_execute", count_statement, named=True)
        try:
            response = client.get(f"{BASE}/runs/{work.run_id}")
        finally:
            event.remove(engine, "before_cursor_execute", count_statement)
        assert response.status_code == 200
        assert len(response.json()["progress"]["papers"]) == count
        counts.append(len(statements))
    assert counts[0] == counts[1]
    assert counts[0] <= 20


def test_progress_survives_removed_topic_and_rubric_configuration(survey_ui):
    harness, _, client, _ = survey_ui
    work = _prepared_run(survey_ui, 1)
    harness.ctx = replace(harness.ctx, topics={}, rubrics={})
    response = client.get(f"{BASE}/runs/{work.run_id}")
    assert response.status_code == 200
    assert len(response.json()["progress"]["papers"]) == 1


def test_progress_groups_candidates_by_venue_with_metric_and_preprint_counts(survey_ui):
    harness, source, client, csrf = survey_ui
    known = VenueEntry(name="Known Journal", issn="2041-1723", tier="Q1", impact_factor=3.5)
    harness.ctx = replace(harness.ctx, venue_catalog=VenueCatalog(entries=(known,)))
    source.records = (
        SourceRecord(title="By issn", abstract="alpha", doi="10.1000/a", issn="20411723"),
        SourceRecord(title="By name", abstract="alpha", doi="10.1000/b", venue="known journal"),
        SourceRecord(title="Preprint", abstract="alpha", doi="10.1000/d", arxiv_id="2601.00001"),
        SourceRecord(title="Other", abstract="alpha", doi="10.1000/c", venue="Other Venue"),
    )
    plan = _preview(client, csrf)
    run_id = _confirm(client, csrf, plan["id"]).json()["run_id"]
    prepare(harness.ctx, harness.ctx.store.surveys.preview(plan["id"]), run_id, 1)
    progress = client.get(f"{BASE}/runs/{run_id}").json()["progress"]
    rows = {row["title"]: row for row in progress["papers"]}
    assert rows["By issn"]["issn"] == "20411723"
    assert rows["By issn"]["publication"] == {
        "tier": "Q1",
        "has_impact_factor": True,
        "preprint": False,
    }
    assert rows["By name"]["venue"] == "known journal"
    assert rows["Preprint"]["publication"] == {
        "tier": None,
        "has_impact_factor": False,
        "preprint": True,
    }
    assert progress["venues"] == {
        "total": 4,
        "with_metrics": 2,
        "preprints": 1,
        "items": [
            {"name": "Known Journal", "count": 2, "tier": "Q1", "preprint": False},
            {"name": "Other Venue", "count": 1, "tier": None, "preprint": False},
            {"name": None, "count": 1, "tier": None, "preprint": True},
        ],
    }


def test_uncollected_progress_has_empty_venue_summary(survey_ui):
    _, _, client, csrf = survey_ui
    plan = _preview(client, csrf)
    progress = _confirm(client, csrf, plan["id"]).json()["progress"]
    assert progress["venues"] == {"total": 0, "with_metrics": 0, "preprints": 0, "items": []}
