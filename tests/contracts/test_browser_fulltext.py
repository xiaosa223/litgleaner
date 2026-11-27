from unittest.mock import Mock

import pytest

from litgleaner.adapters.fulltext.browser import BrowserFullText
from litgleaner.domain.errors import WaitingForWork
from litgleaner.domain.identity import Alias
from litgleaner.ports.browser_bridge import BrowserBridge, BrowserTaskOutcome
from litgleaner.ports.fulltext import FullText, FullTextRequest

REQUEST = FullTextRequest("paper", "Title", (Alias("doi", "10.1000/demo"),))


def test_browser_returns_subscribed_pdf():
    bridge = Mock(spec=BrowserBridge)
    bridge.fetch_pdf.return_value = BrowserTaskOutcome("ok", b"%PDF-")
    assert BrowserFullText(bridge, {"timeout_seconds": 5}).fetch(REQUEST) == FullText(
        b"%PDF-", "subscribed", "browser"
    )
    bridge.fetch_pdf.assert_called_once_with("paper", "10.1000/demo", "Title", timeout_seconds=5)


def test_browser_skips_without_bridge_or_doi_and_on_not_found():
    bridge = Mock(spec=BrowserBridge)
    bridge.fetch_pdf.return_value = BrowserTaskOutcome("not_found")
    assert BrowserFullText().fetch(REQUEST) is None
    assert BrowserFullText(bridge).fetch(FullTextRequest("paper", "Title", ())) is None
    bridge.fetch_pdf.assert_not_called()
    assert BrowserFullText(bridge).fetch(REQUEST) is None


@pytest.mark.parametrize(
    ("reason", "message"),
    [
        ("captcha", "人机验证"),
        ("sign-in", "登录"),
        ("site-access", "访问权限"),
        ("disconnected", "重新连接"),
        ("timeout", "超时"),
    ],
)
def test_browser_attention_preserves_wait_source(reason, message):
    bridge = Mock(spec=BrowserBridge)
    bridge.fetch_pdf.return_value = BrowserTaskOutcome("attention", reason=reason)
    with pytest.raises(WaitingForWork, match=message) as caught:
        BrowserFullText(bridge).fetch(REQUEST)
    assert caught.value.retry_after_seconds == 30
    assert caught.value.source == "browser"
