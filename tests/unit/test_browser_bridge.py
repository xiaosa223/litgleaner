import io
import json
import os
import struct
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from litgleaner import browser_host
from litgleaner.domain.errors import InvalidRequest
from litgleaner.infra.browser_bridge import LocalBrowserBridge
from litgleaner.infra.browser_native_host import (
    EXTENSION_ID,
    EXTENSION_PUBLIC_KEY,
    NATIVE_HOST_NAME,
    derive_extension_id,
    ensure_native_host_registered,
)
from litgleaner.ports.browser_bridge import BrowserTaskOutcome


def test_offline_acquisition_does_not_wait_and_pairing_survives_restart(tmp_path):
    bridge = LocalBrowserBridge(tmp_path)
    assert bridge.fetch_pdf("paper", "10.1000/demo", "Title") == BrowserTaskOutcome(
        "not_found", reason="unpaired"
    )
    bridge.attach_service("http://127.0.0.1:1000", "instance")
    _, token, _ = bridge.pairing_info()
    if os.name != "nt":
        assert bridge.bridge_file.stat().st_mode & 0o777 == 0o600
    assert bridge.verify_token(token)
    assert not bridge.verify_token(token + "x")
    assert bridge.poll_next(0, client_label="test") == (None, False)
    assert bridge.status().connected and bridge.status().last_seen_at
    restored = LocalBrowserBridge(tmp_path)
    assert restored.status().paired and not restored.status().connected
    assert restored.fetch_pdf("paper", "10.1000/demo", "Title") == BrowserTaskOutcome(
        "attention", reason="disconnected"
    )


def test_opt_in_requires_browser_even_before_pairing(tmp_path):
    bridge = LocalBrowserBridge(tmp_path)
    bridge.configure(wait_when_disconnected=True)
    assert bridge.fetch_pdf("paper", "10.1000/demo", "Title").reason == "disconnected"


def test_tasks_are_serial_and_throttled(tmp_path):
    interval = 0.08
    bridge = LocalBrowserBridge(tmp_path, min_interval_seconds=interval)
    bridge.poll_next(0)
    with ThreadPoolExecutor(2) as pool:
        first = pool.submit(bridge.fetch_pdf, "first", "10.1000/first", "First", timeout_seconds=2)
        task, _ = bridge.poll_next(1)
        assert task is not None and task.paper_id == "first"
        second = pool.submit(
            bridge.fetch_pdf, "second", "10.1000/second", "Second", timeout_seconds=2
        )
        assert bridge.poll_next(0.01) == (None, False)
        assert bridge.request_focus()
        assert bridge.poll_next(0) == (None, True)
        completed = time.monotonic()
        assert bridge.complete_pdf(task.task_id, b"pdf")
        assert first.result(1) == BrowserTaskOutcome("ok", b"pdf")
        task2, _ = bridge.poll_next(1)
        assert time.monotonic() - completed >= interval
        assert task2 is not None and task2.paper_id == "second"
        assert not bridge.complete_pdf(task.task_id, b"late")
        assert bridge.fail_task(task2.task_id, status="not_found", reason="no-pdf")
        assert second.result(1).reason == "no-pdf"


def test_task_times_out_and_cannot_be_completed_late(tmp_path):
    bridge = LocalBrowserBridge(tmp_path)
    bridge.poll_next(0)
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(
            bridge.fetch_pdf, "paper", "10.1000/demo", "Title", timeout_seconds=0.2
        )
        task, _ = bridge.poll_next(1)
        assert task is not None
        assert pending.result(1).reason == "timeout"
        assert not bridge.complete_pdf(task.task_id, b"late")


@pytest.mark.parametrize(
    "template",
    [
        "http://proxy.example/{url}",
        "https://name:password@proxy.example/{url}",
        "https://proxy.example/",
        "https://{doi}/",
        "https://proxy.example/{url!r}",
        "https://proxy.example/{doi}/{unknown}",
        "https://proxy.example\\@wrong.example/{url}",
        "https://proxy.example:invalid/{url}",
        "https://proxy.example/{url:}",
    ],
)
def test_proxy_template_rejects_invalid_urls(tmp_path, template):
    with pytest.raises(InvalidRequest):
        LocalBrowserBridge(tmp_path).configure(proxy_url_template=template)


def test_proxy_template_encodes_values_and_supports_reset(tmp_path):
    bridge = LocalBrowserBridge(tmp_path)
    bridge.configure(proxy_url_template="https://proxy.example/?url={url}&doi={doi}")
    bridge.poll_next(0)
    with ThreadPoolExecutor(1) as pool:
        pending = pool.submit(
            bridge.fetch_pdf, "paper", "10.1000/demo?x", "Title", timeout_seconds=2
        )
        task, _ = bridge.poll_next(1)
        assert task is not None
        assert task.target_url == (
            "https://proxy.example/?url=https%3A%2F%2Fdoi.org%2F10.1000%2Fdemo%253Fx"
            "&doi=10.1000%2Fdemo%3Fx"
        )
        assert bridge.complete_pdf(task.task_id, b"pdf")
        assert pending.result(1).status == "ok"
    bridge.configure(proxy_url_template=None)
    assert LocalBrowserBridge(tmp_path).status().proxy_url_template is None


def test_native_host_registration_matches_extension_manifest(tmp_path):
    extension = Path(__file__).parents[2] / "web/browser-extension/manifest.json"
    assert derive_extension_id(EXTENSION_PUBLIC_KEY) == EXTENSION_ID
    if extension.is_file():
        assert json.loads(extension.read_text())["key"] == EXTENSION_PUBLIC_KEY
    bridge = LocalBrowserBridge(tmp_path)
    directory = tmp_path / "test-browser"
    ensure_native_host_registered(
        tmp_path, bridge.bridge_file, python_executable="/fake/python", target_dirs=[directory]
    )
    manifest = json.loads((directory / f"{NATIVE_HOST_NAME}.json").read_text())
    assert manifest["allowed_origins"] == [f"chrome-extension://{EXTENSION_ID}/"]
    wrapper = Path(manifest["path"])
    wrapper_text = wrapper.read_text(encoding="utf-8")
    assert "litgleaner.browser_host" in wrapper_text and "--bridge-file" in wrapper_text
    if os.name != "nt":
        assert wrapper.stat().st_mode & 0o700 == 0o700


def test_native_host_stdio_discovery(tmp_path):
    bridge = LocalBrowserBridge(tmp_path)
    bridge.attach_service("http://127.0.0.1:1000", "instance")
    url, token, instance = bridge.pairing_info()
    request = b'{"type":"discover"}'
    source = io.BytesIO(struct.pack("<I", len(request)) + request)
    sink = io.BytesIO()
    browser_host.serve(bridge.bridge_file, source, sink)
    (size,) = struct.unpack("<I", sink.getvalue()[:4])
    payload = sink.getvalue()[4:]
    assert len(payload) == size
    assert json.loads(payload) == {"ok": True, "url": url, "token": token, "instance_id": instance}
