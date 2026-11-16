import pytest

from litgleaner.application.job_runner import run_stage
from litgleaner.domain.errors import (
    BudgetExceeded,
    ModelConfigurationRequired,
    PermanentError,
    StillProcessing,
    TransientError,
    WaitingForWork,
)
from tests.e2e.test_job_runner import ScopedStage, _spec


@pytest.mark.parametrize(
    "outcome",
    [
        None,
        StillProcessing("processing", 10),
        TransientError("retry"),
        PermanentError("dead"),
        BudgetExceeded("budget"),
        ModelConfigurationRequired("triage"),
    ],
)
def test_runner_stores_source_only_while_waiting_for_work(harness, outcome):
    stage = ScopedStage()
    stage.errors["selected"] = WaitingForWork("请登录，原文保持", 10, source="campus")
    run_stage(harness.ctx, stage, specs=(_spec("selected"),))
    waiting = harness.ctx.store.jobs.get("selected")
    assert waiting.wait_source == "campus"
    assert waiting.last_error == "WaitingForWork: 请登录，原文保持"
    assert waiting.first_deferred_at is None
    harness.clock.advance(seconds=10)
    if outcome:
        stage.errors["selected"] = outcome
    run_stage(harness.ctx, stage, specs=())
    assert harness.ctx.store.jobs.get("selected").wait_source is None
