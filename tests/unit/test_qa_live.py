from concurrent.futures import ThreadPoolExecutor

from litgleaner.application.qa_live import QALive


def test_unknown_question_returns_not_live_and_ends():
    live = QALive()
    subscription = live.subscribe("absent")
    assert subscription.get().kind == "not_live"
    assert subscription.closed
    assert subscription.get() is None


def test_bounded_buffer_keeps_latest_draft_and_terminal_event():
    live = QALive(buffer_size=2)
    live.start("q")
    subscriber = live.subscribe("q")
    for index in range(100):
        live.publish("q", "draft", str(index))
    live.publish("q", "final", "q")
    live.finish("q")
    assert subscriber.get().data == "99"
    assert subscriber.get().kind == "final"
    assert subscriber.closed


def test_late_subscriber_replays_current_phase_and_draft():
    live = QALive()
    live.start("q")
    live.publish("q", "phase", "generating")
    live.publish("q", "draft", "hello")
    with live.subscribe("q") as subscription:
        assert subscription.get().data == "generating"
        assert subscription.get().data == "hello"
    assert subscription.closed
    assert live.subscriber_count("q") == 0


def test_parallel_publish_and_cancel_are_safe():
    live = QALive(buffer_size=3)
    live.start("q")
    subscriptions = [live.subscribe("q") for _ in range(16)]
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda index: live.publish("q", "draft", str(index)), range(200)))
        list(pool.map(lambda subscription: subscription.close(), subscriptions))
    assert live.subscriber_count("q") == 0
    live.finish("q")
    assert live.subscribe("q").get().kind == "not_live"


def test_live_questions_and_subscribers_are_bounded_without_losing_completion():
    live = QALive(max_questions=1, max_subscribers=1)
    live.start("first")
    first = live.subscribe("first")
    assert live.subscribe("first").get().kind == "not_live"
    live.start("second")
    assert first.get().kind == "not_live"
    assert first.closed
    assert live.subscribe("first").get().kind == "not_live"
    live.publish("second", "final", "second")
    last = live.subscribe("second")
    assert last.get().kind == "final"
    live.finish("second")
    assert last.closed
