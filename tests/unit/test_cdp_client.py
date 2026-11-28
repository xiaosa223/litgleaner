import base64
import hashlib
import json
import os
import stat
import subprocess
import time
from importlib import import_module
from unittest.mock import Mock

import pytest

from litgleaner.infra import academic_browser_dom as dom
from litgleaner.infra.cdp_client import BrowserBinary, CdpBrowser, CdpSession
from litgleaner.infra.cdp_websocket import LoopbackWebSocket
from litgleaner.infra.publisher_profiles import publisher_profile

CDP = import_module("litgleaner.infra.cdp_client")
PROFILE = publisher_profile("10.1109/test")


def test_loopback_upgrade_masks_client_frames_and_handles_ping_and_fragments(monkeypatch):
    key = bytes(16)
    accept = base64.b64encode(
        hashlib.sha1(base64.b64encode(key) + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest()
    )
    fake = Mock()
    fake.recv.side_effect = [
        b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\n"
        b"Connection: keep-alive, Upgrade\r\n"
        + b"Sec-WebSocket-Accept: "
        + accept
        + b"\r\n\r\n\x01\x03abc",
        b"\x89\x01!\x80\x02de",
    ]
    connect = Mock(return_value=fake)
    monkeypatch.setattr("socket.create_connection", connect)
    monkeypatch.setattr("os.urandom", bytes)
    ws = LoopbackWebSocket.connect(9500, "/devtools/browser/abcd")
    assert ws.receive_text(time.monotonic() + 1) == "abcde"
    ws.send_text("hello")
    connect.assert_called_once_with(("127.0.0.1", 9500), timeout=5.0)
    assert [call.args[0] for call in fake.sendall.call_args_list][1:] == [
        b"\x8a\x81\x00\x00\x00\x00!",
        b"\x81\x85\x00\x00\x00\x00hello",
    ]


def test_launch_only_passes_dedicated_profile_and_required_arguments(tmp_path, monkeypatch):
    profile = tmp_path / "dedicated"
    downloads = tmp_path / "downloads"
    process = Mock()
    process.poll.return_value = None

    def launch(args, **kwargs):
        (profile / "DevToolsActivePort").write_text("9500\n/devtools/browser/abcd\n")
        return process

    launcher = Mock(side_effect=launch)
    ws = Mock()
    ws.receive_text.side_effect = ['{"id":1,"result":{}}', '{"id":2,"result":{}}']
    monkeypatch.setattr(subprocess, "Popen", launcher)
    monkeypatch.setattr(LoopbackWebSocket, "connect", Mock(return_value=ws))
    browser = CdpBrowser(BrowserBinary("Desktop Browser", tmp_path / "browser"), profile, downloads)
    browser.launch()
    assert launcher.call_args.args[0] == [
        str(tmp_path / "browser"),
        f"--user-data-dir={profile}",
        "--remote-debugging-port=0",
        "--no-first-run",
        "--no-default-browser-check",
        "about:blank",
    ]
    if os.name != "nt":
        assert stat.S_IMODE(profile.stat().st_mode) == 0o700
    assert json.loads(ws.send_text.call_args.args[0])["params"] == {
        "behavior": "allowAndName",
        "downloadPath": str(downloads),
        "eventsEnabled": True,
    }
    browser.close()
    ws.close.assert_called_once()


def test_session_captures_only_its_network_and_download_events(tmp_path, monkeypatch):
    browser = CdpBrowser(BrowserBinary("Browser", tmp_path / "exe"), tmp_path, tmp_path)
    pdf = b"%PDF-1.7"
    methods = {
        "Page.getFrameTree": {"frameTree": {"frame": {"id": "our-frame"}}},
        "Network.getResponseBody": {"base64Encoded": True, "body": base64.b64encode(pdf).decode()},
    }
    call = Mock(side_effect=lambda method, *args, **kwargs: methods.get(method, {}))
    monkeypatch.setattr(browser, "call", call)
    session = CdpSession(browser, "our-session")
    browser.events.extend(
        [
            {"method": "Browser.downloadWillBegin", "params": {"guid": "bad", "frameId": "other"}},
            {"method": "Browser.downloadProgress", "params": {"guid": "bad", "state": "completed"}},
            {
                "method": "Browser.downloadWillBegin",
                "params": {"guid": "abc", "frameId": "our-frame"},
            },
            {"method": "Browser.downloadProgress", "params": {"guid": "abc", "state": "completed"}},
            {
                "method": "Network.responseReceived",
                "sessionId": "our-session",
                "params": {"requestId": "good", "response": {"mimeType": "application/pdf"}},
            },
            {
                "method": "Network.loadingFinished",
                "sessionId": "our-session",
                "params": {"requestId": "good"},
            },
        ]
    )
    (tmp_path / "abc").write_bytes(pdf)
    (tmp_path / "bad").write_bytes(b"unrelated")
    assert session.wait_for_download(0, lambda: None) == (pdf, pdf)
    assert (tmp_path / "bad").read_bytes() == b"unrelated"
    assert not (tmp_path / "abc").exists()


@pytest.mark.parametrize("reason", ["captcha", "sign-in"])
def test_action_guard_turns_dom_checkpoint_into_attention(reason):
    session = Mock()
    session.evaluate.return_value = reason
    with pytest.raises(dom.BrowserAttention, match=reason):
        dom.click_sso_entry(session, PROFILE, ("Example University",))
    script = session.evaluate.call_args.args[0]
    assert script.index("if (reason) return reason;") < script.index("chosen.click()")
    session.navigate.assert_not_called()


def test_detect_binary_override(tmp_path, monkeypatch):
    binary = tmp_path / "installed-browser"
    binary.touch(mode=0o700)
    monkeypatch.setenv("LITGLEANER_ACADEMIC_BROWSER_BIN", str(binary))
    assert CDP.detect_local_browser() == BrowserBinary("installed-browser", binary)


def test_dom_zero_config_sso_and_loopback_fetch_checks():
    session = Mock()
    session.evaluate.return_value = True
    assert dom.looks_logged_out(session, PROFILE) is True
    assert dom.has_institution_picker(session, PROFILE) is True
    assert dom.has_access_gate(session, PROFILE) is True
    assert dom.fetch_pdf_in_page(session, "http://127.0.0.1:8080/article.pdf") is True
    assert dom.fetch_pdf_in_page(session, "javascript:alert(1)") is False
