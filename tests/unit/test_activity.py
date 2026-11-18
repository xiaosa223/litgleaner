from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace

import pytest

from litgleaner.application.activity import MAX_ACTIVITIES, ActivityBoard, current_job_key
from litgleaner.application.job_runner import _attempt
from litgleaner.application.stages.base import Stage
from litgleaner.application.stages.fulltext import _acquire
from litgleaner.application.survey_jobs import SurveyChild
from litgleaner.domain.errors import WaitingForWork
from litgleaner.ports.fulltext import FullTextRequest
from litgleaner.ports.store import Job


def test_activity_is_bounded_and_keeps_recent_registrations():
    board = ActivityBoard()
    for index in range(MAX_ACTIVITIES + 5):
        board.register(str(index), str(index), "triage", str(index))
    assert len(board.snapshot()) == MAX_ACTIVITIES
    assert board.snapshot()[0].key == "5"
    board.clear("missing")
    board.clear("5")
    assert len(board.snapshot()) == MAX_ACTIVITIES - 1


def test_provider_update_preserves_start_and_returns_immutable_snapshot():
    board = ActivityBoard()
    board.register("job", "paper", "acquire", "start")
    previous = board.snapshot()
    board.set_provider("job", "provider")
    current = board.snapshot()[0]
    assert current.since == "start" and current.provider == "provider"
    assert previous[0].provider is None
    board.set_provider("missing", "provider")
    assert len(board.snapshot()) == 1


def test_concurrent_registration_snapshot_and_clear():
    board = ActivityBoard()

    def change(index):
        key = str(index)
        board.register(key, key, "extract", "start")
        assert len(board.snapshot()) <= MAX_ACTIVITIES
        board.clear(key)

    with ThreadPoolExecutor(max_workers=12) as pool:
        list(pool.map(change, range(1000)))
    assert board.snapshot() == ()


@pytest.mark.parametrize("fails", [False, True])
def test_runner_registers_child_stage_and_clears_after_processing(fails):
    board = ActivityBoard()
    ctx = SimpleNamespace(activity=board, now_iso=lambda: "start")

    class Delegate(Stage):
        name = "triage"

        def process(self, ctx, payload):
            current = board.snapshot()[0]
            assert (current.key, current.paper_id, current.stage) == ("key", "paper", "triage")
            if fails:
                raise ValueError("failed")

    error = _attempt(
        ctx,
        SurveyChild(Delegate()),
        Job("key", "survey_child", {"paper_id": "paper"}, "pending", 0, None),
    )
    assert isinstance(error, ValueError) if fails else error is None
    assert board.snapshot() == ()


def test_score_activity_resolves_assessment_paper():
    board = ActivityBoard()
    ctx = SimpleNamespace(
        activity=board,
        now_iso=lambda: "start",
        store=SimpleNamespace(
            judgments=SimpleNamespace(
                get_assessment=lambda identifier: SimpleNamespace(paper_id="p")
            )
        ),
    )

    class Score(Stage):
        name = "score"

        def process(self, ctx, payload):
            assert board.snapshot()[0].paper_id == "p"

    job = Job("score-key", "score", {"assessment_id": 1}, "pending", 0, None)
    assert _attempt(ctx, Score(), job) is None
    assert board.snapshot() == ()


@pytest.mark.parametrize("fails", [False, True])
def test_acquire_exposes_provider_and_clears_direct_activity(fails):
    board = ActivityBoard()

    class Provider:
        name = "campus"

        def fetch(self, request):
            item = board.snapshot()[0]
            assert (item.paper_id, item.stage, item.provider) == ("p", "acquire", "campus")
            if fails:
                raise WaitingForWork("登录")

    ctx = SimpleNamespace(activity=board, now_iso=lambda: "start", fulltext=(Provider(),))
    if fails:
        with pytest.raises(WaitingForWork):
            _acquire(ctx, FullTextRequest("p", "title", ()))
    else:
        assert _acquire(ctx, FullTextRequest("p", "title", ())) == (None, None)
    assert board.snapshot() == ()


def test_parallel_runner_activity_uses_distinct_task_keys():
    board, barrier = ActivityBoard(), Barrier(2)
    ctx = SimpleNamespace(activity=board, now_iso=lambda: "start")

    class Parallel(Stage):
        name = "extract"

        def process(self, ctx, payload):
            assert current_job_key.get() == payload["paper_id"]
            barrier.wait(timeout=5)
            assert {item.key for item in board.snapshot()} == {"a", "b"}
            barrier.wait(timeout=5)

    jobs = [Job(key, "extract", {"paper_id": key}, "pending", 0, None) for key in ("a", "b")]
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(_attempt, ctx, Parallel(), job) for job in jobs]
        assert [future.result() for future in futures] == [None, None]
    assert current_job_key.get() is None and board.snapshot() == ()


@pytest.mark.parametrize("failure", ["query", "register"])
@pytest.mark.parametrize("stage_fails", [False, True])
def test_activity_failure_is_logged_without_replacing_task_result(
    failure, stage_fails, monkeypatch, caplog
):
    board, processed = ActivityBoard(), []

    def broken(*args):
        raise RuntimeError("activity unavailable")

    ctx = SimpleNamespace(
        activity=board,
        now_iso=lambda: "start",
        store=SimpleNamespace(judgments=SimpleNamespace(get_assessment=broken)),
    )
    if failure == "register":
        monkeypatch.setattr(board, "register", broken)

    class Score(Stage):
        name = "score"

        def process(self, ctx, payload):
            processed.append(current_job_key.get())
            if stage_fails:
                raise ValueError("task failed")

    payload = {"assessment_id": 1} if failure == "query" else {"paper_id": "p"}
    error = _attempt(ctx, Score(), Job("key", "score", payload, "pending", 0, None))
    assert processed == ["key"]
    assert str(error) == "task failed" if stage_fails else error is None
    assert "activity unavailable" in caplog.text
    assert board.snapshot() == () and current_job_key.get() is None
