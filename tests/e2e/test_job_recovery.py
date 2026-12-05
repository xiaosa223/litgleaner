import pytest

from litgleaner.application.job_runner import run_stage
from litgleaner.application.stages.discover import DiscoverStage
from litgleaner.application.stages.fulltext import AcquireStage, ParseStage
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
