"""全文来源按顺序尝试：某个来源出错时继续下一个，全部失败才把错误交给调度重试。"""

import pytest

from litgleaner.application.stages.fulltext import first_available
from litgleaner.domain.errors import AuthFailed, RateLimited, WaitingForWork
from litgleaner.ports.fulltext import FullText, FullTextRequest

REQUEST = FullTextRequest("P", "Paper", ())
PDF = b"%PDF-1.7 body"


class Provider:
    def __init__(self, name: str, result: FullText | Exception | None) -> None:
        self.name = name
        self.result = result
        self.calls = 0

    def fetch(self, request: FullTextRequest) -> FullText | None:
        self.calls += 1
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def test_error_in_one_provider_does_not_block_the_next():
    broken = Provider("a", RateLimited("busy"))
    good = Provider("b", FullText(PDF, "open", "b"))
    assert first_available((broken, good), REQUEST) == good.result


def test_non_pdf_content_is_skipped():
    html = Provider("a", FullText(b"<html>", "open", "a"))
    good = Provider("b", FullText(PDF, "open", "b"))
    assert first_available((html, good), REQUEST) == good.result


def test_nothing_found_without_errors_means_unavailable():
    assert first_available((Provider("a", None),), REQUEST) is None


def test_all_failed_with_errors_raises_first_error_for_retry():
    with pytest.raises(RateLimited):
        first_available((Provider("a", RateLimited("busy")), Provider("b", None)), REQUEST)


def test_permanent_errors_are_also_surfaced_when_nothing_found():
    with pytest.raises(AuthFailed):
        first_available((Provider("a", AuthFailed("key")),), REQUEST)


def test_retryable_error_is_preferred_over_permanent_one():
    providers = (Provider("a", AuthFailed("key")), Provider("b", RateLimited("busy")))
    with pytest.raises(RateLimited):
        first_available(providers, REQUEST)


def test_attempt_callback_precedes_each_provider_and_stops_after_success():
    attempted = []

    class Observed(Provider):
        def fetch(self, request):
            assert attempted[-1] == self.name
            return super().fetch(request)

    providers = (
        Observed("a", None),
        Observed("b", FullText(PDF, "open", "b")),
        Observed("c", None),
    )
    assert first_available(providers, REQUEST, on_attempt=attempted.append).provider == "b"
    assert attempted == ["a", "b"]


def test_waiting_error_preserves_provider_and_retry_delay_after_fallback():
    providers = (Provider("campus", WaitingForWork("请登录", 19)), Provider("other", None))
    with pytest.raises(WaitingForWork, match=r"^请登录$") as caught:
        first_available(providers, REQUEST)
    assert caught.value.retry_after_seconds == 19
    assert caught.value.source == "campus"


def test_waiting_error_source_is_optional_and_keyword_only():
    assert WaitingForWork("local", 12).source is None
    error = WaitingForWork("original message", 12, source="provider")
    assert str(error) == "original message" and error.source == "provider"
    with pytest.raises(TypeError):
        WaitingForWork("local", 12, "provider")
