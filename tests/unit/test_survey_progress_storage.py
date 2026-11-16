import pytest
from sqlalchemy import event

from litgleaner.domain.citation import Citation
from litgleaner.domain.identity import Alias
from litgleaner.domain.paper import Paper
from litgleaner.infra.db.migrate import upgrade_database
from litgleaner.infra.db.schema import assessment, score
from litgleaner.infra.db.store import SqlStore
from litgleaner.ports.store import Artifact, FullTextState, JobSpec, TriageResult


@pytest.fixture
def store(tmp_path):
    url = f"sqlite:///{tmp_path / 'progress.db'}"
    upgrade_database(url)
    instance = SqlStore(url)
    yield instance
    instance._db.dispose()


def _paper(store, id_):
    store.papers.insert(Paper(id_, id_, id_, None, (), None, None, None, "2026-01-01"))


def test_progress_facts_are_batched_scoped_and_use_pdf_producer(store):
    _paper(store, "a")
    store.papers.add_artifact(Artifact("sha", "pdf", "pdf", 4, "provider", None), "2026-01-02")
    store.papers.save_fulltext(FullTextState("a", "available", pdf_sha256="sha"), "2026-01-03")
    store.judgments.save_triage(
        TriageResult("a", "topic", "hash", False, "excluded", "v", "m"), "2026-01-04"
    )
    calls = []
    event.listen(store._db._engine, "before_cursor_execute", lambda *args: calls.append(args[2]))
    fact = store.surveys.progress_facts(("a",), "topic", "hash")[0]
    count = len(calls)
    assert fact.provider == "provider" and fact.relevant is False and fact.reason == "excluded"
    assert fact.changed_at == "2026-01-04" and fact.score is None
    calls.clear()
    for index in range(30):
        _paper(store, str(index))
    calls.clear()
    rows = store.surveys.progress_facts(tuple(str(i) for i in range(30)), "topic", "hash")
    assert len(rows) == 30 and len(calls) == count
    assert all(row.relevant is None for row in rows)


def test_waiting_retry_changes_only_future_pending_jobs_in_exact_prefix(store):
    prefix = "survey_child:run:1:acquire:"
    keys = (prefix + "a", prefix + "b", prefix + "c", prefix + "d", prefix + "_other:e")
    for key in keys:
        store.jobs.enqueue(JobSpec(key, "survey_child", {"paper_id": key}), "2026-01-01")
        store.jobs.postpone(key, "WaitingForWork: provider: login", "2026-01-03", "2026-01-01")
        store.jobs.clear_external_wait(key)
    store.jobs.mark_done(keys[1], "2026-01-01")
    store.jobs.mark_retry(keys[2], "ValueError: broken", "2026-01-03", "2026-01-01")
    store.jobs.mark_dead(keys[3], "WaitingForWork: login", "2026-01-01")
    before = store.jobs.get(keys[0])
    assert store.jobs.retry_waiting(prefix, "2026-01-02") == 2
    assert store.jobs.retry_waiting(prefix, "2026-01-02") == 0
    after = store.jobs.get(keys[0])
    assert before == after
    rows = store.jobs.list_by_prefix(prefix)
    assert len(rows) == 5 and rows[0].next_run_at == "2026-01-02"


def _assessment(store, paper_id, topic_id, semantic_hash, stamp):
    store._db.write(
        assessment.insert().values(
            paper_id=paper_id,
            topic_id=topic_id,
            topic_hash="hash",
            semantic_hash=semantic_hash,
            input_hash=stamp,
            levels="{}",
            evidence="{}",
            fulltext_used=False,
            model="m",
            prompt_version="v",
            created_at=stamp,
        )
    )
    return store._db.fetch(assessment.select().order_by(assessment.c.id.desc()).limit(1))[0].id


def test_progress_score_is_scoped_to_current_topic_rubric_and_policy(store):
    _paper(store, "a")
    old = _assessment(store, "a", "topic", "old", "2026-01-02")
    current = _assessment(store, "a", "topic", "current", "2026-01-03")
    other = _assessment(store, "a", "other", "current", "2026-01-04")
    for assessment_id, policy, value, stamp in (
        (old, "p", 1, "2026-01-02"),
        (current, "p", 8, "2026-01-03"),
        (current, "other", 99, "2026-01-04"),
        (other, "p", 10, "2026-01-05"),
    ):
        store._db.write(
            score.insert().values(
                assessment_id=assessment_id,
                policy_hash=policy,
                score=value,
                tier="read",
                provisional=False,
                created_at=stamp,
            )
        )
    fact = store.surveys.progress_facts(
        ("a",),
        "topic",
        "hash",
        semantic_hash="current",
        policy_hash="p",
    )[0]
    assert fact.score == 8 and fact.assessment_id == current
    assert store.surveys.progress_facts(("a",), "topic", "other")[0].score is None


def test_progress_anchor_matches_direct_reference_and_linked_paper_alias(store):
    for id_ in ("a", "b", "anchor", "unrelated"):
        _paper(store, id_)
    store.papers.add_aliases("anchor", (Alias("doi", "10.1000/anchor"),))
    for id_, linked, aliases in (
        ("a", None, (Alias("doi", "10.1000/anchor"),)),
        ("b", "anchor", ()),
    ):
        store.citations.add(
            Citation(
                id_,
                "0",
                "reference",
                "source",
                0,
                linked,
                None,
                aliases,
                (),
                (),
                None,
                "2026-01-02",
            )
        )
    rows = store.surveys.progress_facts(
        ("a", "b", "unrelated"),
        "topic",
        "hash",
        anchor_dois=("10.1000/anchor",),
    )
    assert {row.paper_id for row in rows if row.cites_anchor} == {"a", "b"}
    assert not any(
        row.cites_anchor
        for row in store.surveys.progress_facts(
            ("a", "b"),
            "topic",
            "hash",
        )
    )


def test_waiting_retry_keeps_other_rounds_stages_and_normal_jobs_unchanged(store):
    prefix = "survey_child:run_1:1:acquire:"
    keys = (
        prefix + "a",
        "survey_child:runx1:1:acquire:a",
        "survey_child:run_1:2:acquire:a",
        "survey_child:run_1:1:parse:a",
        "acquire:a",
    )
    for key in keys:
        store.jobs.enqueue(JobSpec(key, "survey_child", {}), "2026-01-01")
        store.jobs.postpone(key, "WaitingForWork: login", "2026-01-03", "2026-01-01")
    assert store.jobs.retry_waiting(prefix, "2026-01-02") == 1
    assert [row.key for row in store.jobs.due("survey_child", "2026-01-02")] == [keys[0]]
    assert len(store.jobs.list_by_prefix(prefix)) == 1


def test_retry_waiting_does_not_bypass_external_processing_or_rate_limits(store):
    prefix = "survey_child:run:1:acquire:"
    for suffix, error in (("a", "RateLimited: quota"), ("b", "StillProcessing: pending")):
        key = prefix + suffix
        store.jobs.enqueue(JobSpec(key, "survey_child", {}), "2026-01-01")
        store.jobs.postpone(key, error, "2026-01-03", "2026-01-01")
    assert store.jobs.retry_waiting(prefix, "2026-01-02") == 0


def test_progress_change_time_compares_utc_offsets(store):
    _paper(store, "a")
    store.papers.save_fulltext(FullTextState("a", "unavailable"), "2026-01-03T03:00:00+08:00")
    store.judgments.save_triage(
        TriageResult("a", "topic", "hash", True, "yes", "v", "m"), "2026-01-02T23:00:00+00:00"
    )
    assert (
        store.surveys.progress_facts(("a",), "topic", "hash")[0].changed_at
        == "2026-01-02T23:00:00+00:00"
    )


@pytest.mark.parametrize("stamp", ["not-a-timestamp", "1700000000", "", "²"])
def test_progress_change_time_tolerates_legacy_non_iso_values(store, stamp):
    _paper(store, "a")
    store.papers.save_fulltext(FullTextState("a", "unavailable"), stamp)
    fact = store.surveys.progress_facts(("a",), "topic", "hash")[0]
    assert fact.paper_id == "a" and fact.changed_at == "2026-01-01"
