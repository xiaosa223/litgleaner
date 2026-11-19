from dataclasses import replace

import pytest

from litgleaner.application.activity import Activity
from litgleaner.application.survey_papers import paper_progress, summarize
from litgleaner.domain.topic import TopicQuery
from litgleaner.ports.survey_progress import PaperFact, ProgressJob


def fact(paper_id="p", **values):
    return replace(
        PaperFact(
            paper_id=paper_id,
            title="Alpha",
            abstract=None,
            changed_at="2026-01-01",
            relevant=None,
            reason=None,
            fulltext_status=None,
            pdf_sha256=None,
            provider=None,
            score=None,
            cites_anchor=False,
            assessment_id=None,
            extraction_exists=False,
        ),
        **values,
    )


def job(stage="triage", status="pending", error=None, **values):
    return ProgressJob(
        key=f"survey_child:r:1:{stage}:p",
        payload={"paper_id": "p"},
        status=status,
        last_error=error,
        first_deferred_at=None,
        updated_at="2026-01-02",
        next_run_at="2026-01-03",
        **values,
    )


@pytest.mark.parametrize(
    ("jobs", "changes", "state", "stage"),
    [
        ((), {}, "queued", "triage"),
        ((job(status="done"),), {}, "done", "triage"),
        ((job(status="dead", error="broken"),), {}, "failed", "triage"),
        ((job(error="TransientError: retry"),), {}, "failed", "triage"),
        (
            (job("acquire", error="WaitingForWork: login", wait_source="campus"),),
            {},
            "waiting",
            "acquire",
        ),
        ((), {"relevant": False, "reason": "x" * 200}, "dropped", "triage"),
        ((), {"score": 80.0, "assessment_id": 1}, "done", "score"),
    ],
)
def test_states_follow_farthest_stage(jobs, changes, state, stage):
    row, _ = paper_progress(fact(**changes), jobs, (), TopicQuery())
    assert (row.state, row.stage) == (state, stage)
    if row.note:
        assert len(row.note) <= 160


def test_keyword_rejection_is_dropped_without_database_reads():
    row, _ = paper_progress(fact(relevant=True), (), (), TopicQuery(include=("unrelated",)))
    assert row.state == "dropped" and row.note


def test_sort_cap_fulltext_and_attention_cover_all_candidates():
    facts = tuple(
        fact(str(i), changed_at=f"{i:04}", provider="campus", pdf_sha256="pdf") for i in range(305)
    )
    papers, fulltext, attention = summarize(facts, (), (), TopicQuery())
    assert len(papers) == 300 and papers[0].paper_id == "304"
    assert [(item.provider, item.count) for item in fulltext] == [("campus", 305), ("missing", 0)]
    assert attention == ()


def test_wait_attention_and_missing_only_after_acquisition_finishes():
    waiting = job("acquire", error="WaitingForWork: complete login", wait_source="campus")
    papers, fulltext, attention = summarize((fact(),), (waiting,), (), TopicQuery())
    assert papers[0].state == "waiting"
    assert not papers[0].pdf_missing
    assert attention[0].provider == "campus" and attention[0].message == "complete login"
    assert attention[0].since == waiting.updated_at
    assert fulltext[-1].count == 0


@pytest.mark.parametrize("status", ["unavailable", "parsed"])
def test_pdf_missing_is_shared_by_each_row_and_the_summary(status):
    papers, fulltext, _ = summarize(
        (
            fact("no-pdf", fulltext_status=status),
            fact("pdf", fulltext_status="parsed", pdf_sha256="pdf"),
        ),
        (),
        (),
        TopicQuery(),
    )
    assert {row.paper_id: row.pdf_missing for row in papers} == {"no-pdf": True, "pdf": False}
    assert fulltext[-1].count == 1


def test_active_paper_is_running_and_other_papers_are_unchanged():
    active = (Activity("survey_child:r:1:acquire:p", "p", "acquire", "2026-01-04", "campus"),)
    papers, _, attention = summarize((fact(), fact("other")), (), active, TopicQuery())
    assert papers[0].paper_id == "p" and papers[0].state == "running"
    assert papers[0].stage == "acquire" and papers[0].fulltext_source is None
    assert papers[1].state == "queued" and attention == ()


def test_later_success_supersedes_earlier_failure():
    earlier = job("acquire", "dead", "failed provider")
    later = job("assess", "done")
    row, notice = paper_progress(fact(), (earlier, later), (), TopicQuery())
    assert (row.stage, row.state, row.note, notice) == ("assess", "done", None, None)


def test_external_processing_is_waiting_without_requesting_user_action():
    pending = replace(
        job("acquire", error="StillProcessing: queued"), first_deferred_at="2026-01-01"
    )
    row, attention = paper_progress(fact(), (pending,), (), TopicQuery())
    assert row.state == "waiting" and attention is None


def test_score_job_is_matched_by_assessment_id():
    score_job = replace(
        job("score", status="dead", error="cannot score"), payload={"assessment_id": 42}
    )
    papers, _, _ = summarize(
        (fact(assessment_id=42), fact("other")), (score_job,), (), TopicQuery()
    )
    rows = {row.paper_id: row for row in papers}
    assert (rows["p"].stage, rows["p"].state) == ("score", "failed")
    assert rows["other"].state == "queued"


def test_model_task_budget_is_waiting_without_user_attention():
    row, notice = paper_progress(
        fact(), (job(error="TaskBudgetExceeded: daily budget"),), (), TopicQuery()
    )
    assert row.state == "waiting" and notice is None


def test_attention_source_comes_from_column_and_message_is_unchanged():
    pending = job(
        "acquire",
        error="WaitingForWork: 原文 [provider=not-the-source] 请登录",
        wait_source="structured-source",
    )
    _, _, notices = summarize((fact(),), (pending,), (), TopicQuery())
    assert notices[0].provider == "structured-source"
    assert notices[0].message == "原文 [provider=not-the-source] 请登录"


@pytest.mark.parametrize("key", ["survey_child:r:1:unknown:p", "malformed"])
def test_unknown_job_stage_does_not_override_known_progress(key):
    unknown = replace(job(), key=key, status="dead", last_error="unknown stage")
    row, notice = paper_progress(fact(), (job("parse", "done"), unknown), (), TopicQuery())
    assert (row.stage, row.state, row.note, notice) == ("parse", "done", None, None)


def test_unknown_activity_stage_does_not_mark_paper_running():
    active = (Activity("unknown", "p", "unknown", "2026-01-04"),)
    row, notice = paper_progress(fact(), (), active, TopicQuery())
    assert (row.stage, row.state, notice) == ("triage", "queued", None)
