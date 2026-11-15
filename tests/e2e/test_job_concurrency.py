"""阶段内并发（ADR 0015）：只有 process 并行，队列状态仍由调度线程逐个写入。"""

import threading
from dataclasses import replace

from litgleaner.application.job_runner import run_stage
from litgleaner.application.stages.base import Stage
from litgleaner.application.survey_jobs import SurveyChild
from litgleaner.domain.errors import BudgetExceeded, RateLimited
from litgleaner.ports.store import JobSpec
from tests.e2e.conftest import Harness


def _specs(count: int, stage: str = "probe") -> tuple[JobSpec, ...]:
    return tuple(JobSpec(f"{stage}:{index}", stage, {"name": str(index)}) for index in range(count))


class ProbeStage(Stage):
    name = "probe"

    def __init__(self, *, concurrent: bool, barrier: threading.Barrier | None = None) -> None:
        self.concurrent = concurrent
        self.barrier = barrier
        self.lock = threading.Lock()
        self.active = self.peak = 0
        self.seen: list[str] = []
        self.errors: dict[str, Exception] = {}

    def plan(self, ctx):
        return ()

    def process(self, ctx, payload):
        with self.lock:
            self.active += 1
            self.peak = max(self.peak, self.active)
            self.seen.append(payload["name"])
        try:
            if self.barrier is not None:
                self.barrier.wait(timeout=5)
            if error := self.errors.get(payload["name"]):
                raise error
        finally:
            with self.lock:
                self.active -= 1


def _ctx(harness: Harness, workers: int):
    return replace(harness.ctx, settings=replace(harness.ctx.settings, job_concurrency=workers))


def test_concurrent_stage_overlaps_up_to_the_configured_workers(harness: Harness):
    stage = ProbeStage(concurrent=True, barrier=threading.Barrier(4))
    report = run_stage(_ctx(harness, 4), stage, specs=_specs(8))
    assert report.done == 8 and not report.errors
    assert stage.peak == 4
    assert all(harness.ctx.store.jobs.get(spec.key).status == "done" for spec in _specs(8))


def test_stage_without_the_flag_stays_serial(harness: Harness):
    stage = ProbeStage(concurrent=False)
    report = run_stage(_ctx(harness, 4), stage, specs=_specs(5))
    assert report.done == 5 and stage.peak == 1


def test_concurrency_of_one_is_serial(harness: Harness):
    stage = ProbeStage(concurrent=True)
    assert run_stage(_ctx(harness, 1), stage, specs=_specs(3)).done == 3
    assert stage.peak == 1


def test_budget_stop_submits_nothing_new_and_keeps_jobs_pending(harness: Harness):
    stage = ProbeStage(concurrent=True)
    stage.errors["0"] = BudgetExceeded("今日预算用完")
    report = run_stage(_ctx(harness, 2), stage, specs=_specs(10))
    assert report.budget_stopped
    assert len(stage.seen) <= 2 + 1
    pending = [
        spec for spec in _specs(10) if harness.ctx.store.jobs.get(spec.key).status == "pending"
    ]
    assert len(pending) == 10 - report.done
    assert all(harness.ctx.store.jobs.get(spec.key).attempts == 0 for spec in pending)


def test_rate_limit_stops_new_submissions_and_records_one_retry(harness: Harness):
    stage = ProbeStage(concurrent=True)
    stage.errors["0"] = RateLimited("429", retry_after_seconds=60)
    report = run_stage(_ctx(harness, 2), stage, specs=_specs(10))
    assert report.retried == 1
    assert len(stage.seen) <= 3
    assert any("限频" in error for error in report.errors)


def test_survey_child_inherits_the_delegate_concurrency():
    assert SurveyChild(ProbeStage(concurrent=True)).concurrent
    assert not SurveyChild(ProbeStage(concurrent=False)).concurrent
