from datetime import UTC, datetime

import pytest
from typer.testing import CliRunner

from litgleaner.application.job_runner import run_stage
from litgleaner.application.stages.discover import DiscoverStage
from litgleaner.application.stages.fulltext import AcquireStage, ParseStage
from litgleaner.cli import app
from litgleaner.domain.errors import PermanentError
from tests.e2e.conftest import Harness, paper


class ProcessExit(BaseException):
    pass


@pytest.mark.parametrize("stage_type", [DiscoverStage, AcquireStage, ParseStage])
def test_restart_after_stage_effect_commits_only_acknowledges_job(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, stage_type: type
):
    stage = stage_type()
    harness.write_papers([paper("NoPDF Replay" if stage.name == "acquire" else "Replay Paper", 5)])
    for prerequisite in ("discover", "triage", "acquire"):
        if prerequisite == stage.name:
            break
        assert harness.run(prerequisite).ok
    jobs = harness.ctx.store.jobs
    spec = next(iter(stage.plan(harness.ctx)))
    scope = frozenset({spec.key})

    def exit_before_ack(*_args):
        raise ProcessExit

    with monkeypatch.context() as patch:
        patch.setattr(jobs, "mark_done", exit_before_ack)
        with pytest.raises(ProcessExit):
            run_stage(harness.ctx, stage, specs=(spec,), allowed_keys=scope)

    assert jobs.get(spec.key).status == "pending"
    if stage.name != "discover":
        state = harness.ctx.store.papers.get_fulltext(spec.payload["paper_id"])
        assert state is not None and state.status == (
            "unavailable" if stage.name == "acquire" else "parsed"
        )

    ctx = harness.rebuild()
    adapter, entry = {
        "discover": (type(next(iter(ctx.sources.values()))), "fetch"),
        "acquire": (type(ctx.fulltext[0]), "fetch"),
        "parse": (type(ctx.parser), "parse"),
    }[stage.name]

    def reran_effect(*_args):
        pytest.fail(f"{stage.name} repeated its completed external work")

    monkeypatch.setattr(adapter, entry, reran_effect)
    assert run_stage(ctx, stage, specs=(), allowed_keys=scope).done == 1
    assert ctx.store.jobs.get(spec.key).status == "done"


@pytest.mark.parametrize("cleanup_error", [RuntimeError, ProcessExit])
def test_cleanup_failure_rolls_back_and_resumes_without_reprocessing(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, cleanup_error: type[BaseException]
):
    harness.write_papers([paper("Replay Paper", 5)])
    for prerequisite in ("discover", "triage", "acquire"):
        assert harness.run(prerequisite).ok
    ctx = harness.ctx
    stage = ParseStage()
    (spec,) = stage.plan(ctx)
    scope = frozenset({spec.key})
    paper_id = spec.payload["paper_id"]
    original = ctx.store.papers.get_fulltext(paper_id)
    save = ctx.store.papers.save_fulltext

    def fail_parse(*_args):
        raise PermanentError("parser down")

    def fail_cleanup(state, now):
        save(state, now)
        raise cleanup_error("cleanup broke")

    with monkeypatch.context() as patch:
        patch.setattr(type(ctx.parser), "parse", fail_parse)
        patch.setattr(ctx.store.papers, "save_fulltext", fail_cleanup)
        if cleanup_error is ProcessExit:
            with pytest.raises(ProcessExit):
                run_stage(ctx, stage, specs=(spec,), allowed_keys=scope)
        else:
            report = run_stage(ctx, stage, specs=(spec,), allowed_keys=scope)
            assert (report.dead, report.retried) == (0, 1)
            assert "cleanup broke" in report.errors[0]
            assert run_stage(ctx, stage, specs=(), allowed_keys=scope).dead == 0
            harness.clock.advance(seconds=ctx.settings.backoff_seconds)

    pending = ctx.store.jobs.get(spec.key)
    assert pending.status == "pending" and pending.attempts == 0
    assert ctx.store.papers.get_fulltext(paper_id) == original

    ctx = harness.rebuild()

    def reran_parse(*_args):
        pytest.fail("the failed stage ran again while resuming cleanup")

    monkeypatch.setattr(type(ctx.parser), "parse", reran_parse)
    assert run_stage(ctx, stage, specs=(), allowed_keys=scope).dead == 1
    dead = ctx.store.jobs.get(spec.key)
    assert dead.status == "dead" and dead.attempts == 1 and "parser down" in dead.last_error
    assert ctx.store.papers.get_fulltext(paper_id).status == "failed"


@pytest.mark.parametrize("stage_type", [AcquireStage, ParseStage])
def test_jobs_retry_restores_fulltext_before_the_job_runs(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, stage_type: type
):
    harness.write_papers([paper("Replay Paper", 5)])
    stage = stage_type()
    for prerequisite in ("discover", "triage", "acquire"):
        if prerequisite == stage.name:
            break
        assert harness.run(prerequisite).ok
    ctx = harness.ctx
    (spec,) = stage.plan(ctx)
    paper_id = spec.payload["paper_id"]
    previous = ctx.store.papers.get_fulltext(paper_id)

    def fail_provider(*_args):
        raise PermanentError("provider down")

    adapter, entry = (
        (type(ctx.parser), "parse") if stage.name == "parse" else (type(ctx.fulltext[0]), "fetch")
    )
    with monkeypatch.context() as patch:
        patch.setattr(adapter, entry, fail_provider)
        assert run_stage(ctx, stage, specs=(spec,), allowed_keys=frozenset({spec.key})).dead == 1
    assert ctx.store.jobs.get(spec.key).status == "dead"
    assert ctx.store.papers.get_fulltext(paper_id).status == "failed"

    result = CliRunner().invoke(app, ["jobs", "retry", "--config", str(harness.root / "config")])
    assert result.exit_code == 0 and "已放回 1 个任务" in result.output
    job = ctx.store.jobs.get(spec.key)
    assert job.status == "pending" and job.attempts == 0
    assert ctx.store.papers.get_fulltext(paper_id) == previous
    assert job.last_error is None
    harness.clock.now = datetime.now(UTC)
    if stage.name == "parse":
        monkeypatch.setattr(type(ctx.parser), "parser_id", "fake_parser@2")
        assert tuple(stage.plan(ctx)) == ()
    assert run_stage(ctx, stage).done == 1
    if stage.name == "parse":
        assert ctx.parser.calls == 1
    assert ctx.store.jobs.get(spec.key).status == "done"
