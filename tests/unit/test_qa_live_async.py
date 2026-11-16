import asyncio
from concurrent.futures import ThreadPoolExecutor

import pytest

from litgleaner.application.qa_live import QALive
from litgleaner.server.qa_streaming import _events


def test_global_subscription_limit_is_shared_and_released():
    live = QALive()
    for index in range(33):
        live.start(str(index))
    subscriptions = [live.subscribe(str(index)) for index in range(32)]
    assert live.subscribe("32").get(0).kind == "not_live"
    subscriptions[0].close()
    live.publish("32", "phase", "accepted")
    assert live.subscribe("32").get(0).kind == "phase"


def test_running_question_survives_capacity_pressure():
    live = QALive(max_questions=1)
    live.start("running")
    live.mark_running("running")
    subscription = live.subscribe("running")
    live.start("queued")
    live.publish("queued", "phase", "accepted")
    assert live.subscribe("queued").get(0).data == "accepted"
    live.publish("running", "final", "running")
    assert subscription.get(0).kind == "final"


def test_eviction_prefers_queued_without_subscribers():
    live = QALive(max_questions=2)
    live.start("watched")
    subscription = live.subscribe("watched")
    live.start("idle")
    live.start("new")
    live.publish("watched", "phase", "kept")
    assert subscription.get(0).data == "kept"
    assert live.subscribe("idle").get(0).kind == "not_live"


def test_sse_waits_without_worker_and_wakes_from_publisher_thread(monkeypatch):
    async def exercise():
        live = QALive()
        live.start("q")
        subscription = live.subscribe("q")
        original = subscription.get

        def nonblocking(timeout=0.5):
            assert timeout == 0
            return original(timeout)

        monkeypatch.setattr(subscription, "get", nonblocking)
        stream = _events(subscription)
        pending = asyncio.create_task(anext(stream))
        await asyncio.sleep(0.02)
        assert not pending.done()
        with ThreadPoolExecutor(1) as pool:
            pool.submit(live.publish, "q", "draft", "hello").result()
        assert "hello" in await asyncio.wait_for(pending, 1)
        pending = asyncio.create_task(anext(stream))
        await asyncio.sleep(0.02)
        live.finish("q")
        with pytest.raises(StopAsyncIteration):
            await asyncio.wait_for(pending, 1)
        assert subscription.closed

    asyncio.run(exercise())


def test_finished_empty_subscriptions_release_global_capacity():
    live = QALive()
    for index in range(32):
        key = str(index)
        live.start(key)
        subscription = live.subscribe(key)
        live.finish(key)
        assert subscription.closed
    live.start("new")
    live.publish("new", "phase", "accepted")
    assert live.subscribe("new").get(0).kind == "phase"


def test_draining_finished_subscription_releases_global_capacity():
    live = QALive()
    for index in range(32):
        key = str(index)
        live.start(key)
        subscription = live.subscribe(key)
        live.publish(key, "phase", "running")
        live.finish(key)
        assert subscription.get(0).kind == "phase"
        assert subscription.closed
    live.start("new")
    live.publish("new", "phase", "accepted")
    assert live.subscribe("new").get(0).kind == "phase"
