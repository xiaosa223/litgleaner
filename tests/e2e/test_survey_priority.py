"""调研优先（ADR 0015）：调研进行中，定时流程的模型阶段让路，检索照常。"""

from datetime import timedelta

from litgleaner.ports.store import JobSpec
from tests.e2e.conftest import Harness, paper


def _hold_survey(harness: Harness) -> str:
    key = "survey:01TESTRUN"
    ctx = harness.ctx
    ctx.store.jobs.enqueue(
        JobSpec(key, "survey", {"run_id": "01TESTRUN", "plan_id": "p"}), ctx.now_iso()
    )
    later = (ctx.clock() + timedelta(days=1)).isoformat()
    ctx.store.jobs.postpone(key, "等待本轮前置任务完成", later, ctx.now_iso())
    return key


def test_daily_model_stages_wait_while_a_survey_is_running(harness: Harness):
    harness.write_papers([paper("Top Paper", 5), paper("Good Paper", 3)])
    key = _hold_survey(harness)

    report = harness.run()
    assert harness.ctx.store.stats()["paper"] == 2  # 检索照常
    assert harness.llm_calls("triage") == 0
    assert any("调研" in warning for warning in report.warnings)

    harness.ctx.store.jobs.mark_done(key, harness.ctx.now_iso())
    harness.run()
    assert harness.llm_calls("triage") == 2
