"""Control the dedicated desktop browser through its local DevTools endpoint."""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import deque
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from litgleaner.infra.cdp_websocket import CdpProtocolError, LoopbackWebSocket

MAX_PDF_BYTES = 80_000_000
_ENDPOINT = re.compile(r"/devtools/browser/[a-fA-F0-9-]+")
_GUID = re.compile(r"[a-fA-F0-9-]{1,64}")
_BROWSERS = (
    (
        "Google Chrome",
        "Google Chrome",
        "Google/Chrome/Application/chrome.exe",
        "google-chrome google-chrome-stable",
    ),
    (
        "Microsoft Edge",
        "Microsoft Edge",
        "Microsoft/Edge/Application/msedge.exe",
        "microsoft-edge microsoft-edge-stable",
    ),
    ("Chromium", "Chromium", "Chromium/Application/chrome.exe", "chromium chromium-browser"),
    (
        "Brave",
        "Brave Browser",
        "BraveSoftware/Brave-Browser/Application/brave.exe",
        "brave-browser brave",
    ),
)


@dataclass(frozen=True)
class BrowserBinary:
    name: str
    path: Path


def detect_local_browser() -> BrowserBinary | None:
    override = os.environ.get("LITGLEANER_ACADEMIC_BROWSER_BIN")
    if override:
        path = Path(override).expanduser().absolute()
        if path.is_file() and os.access(path, os.X_OK):
            return BrowserBinary(path.stem, path)
        return None
    for name, mac, windows, linux in _BROWSERS:
        for path in _installed_paths(mac, windows, linux):
            if path.is_file() and os.access(path, os.X_OK):
                return BrowserBinary(name, path)
    return None


def _installed_paths(mac: str, windows: str, linux: str) -> tuple[Path, ...]:
    if sys.platform == "darwin":
        return tuple(
            root / f"{mac}.app/Contents/MacOS/{mac}"
            for root in (Path("/Applications"), Path.home() / "Applications")
        )
    if sys.platform == "win32":
        return tuple(
            Path(root) / windows
            for key in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA")
            if (root := os.environ.get(key))
        )
    return tuple(Path(path) for command in linux.split() if (path := shutil.which(command)))


def _debug_endpoint(
    path: Path, process: subprocess.Popen[bytes], timeout: float, previous: str | None
) -> tuple[int, str]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline and process.poll() is None:
        try:
            published = path.read_text(encoding="ascii")
            if published == previous:
                time.sleep(0.05)
                continue
            port_text, endpoint, *_ = published.splitlines()
            port = int(port_text)
            if 0 < port < 65536 and _ENDPOINT.fullmatch(endpoint):
                return port, endpoint
        except (FileNotFoundError, ValueError):
            pass
        time.sleep(0.05)
    raise CdpProtocolError("The dedicated browser did not publish a debugger endpoint")


class CdpCommandError(CdpProtocolError):
    pass


class CdpBrowser:
    def __init__(self, binary: BrowserBinary, profile_dir: Path, download_dir: Path) -> None:
        self.binary = binary
        self.profile_dir = profile_dir
        self.download_dir = download_dir
        self._process: subprocess.Popen[bytes] | None = None
        self._ws: LoopbackWebSocket | None = None
        self._sequence = 0
        self.events: deque[dict[str, Any]] = deque(maxlen=8192)

    @property
    def running(self) -> bool:
        return self._ws is not None and self._process is not None and self._process.poll() is None

    def launch(self, *, timeout: float = 10.0) -> None:
        if self.running:
            return
        self.close()
        for directory in (self.profile_dir, self.download_dir):
            if directory.is_symlink():
                raise CdpProtocolError("Dedicated browser directory must not be a symlink")
            directory.mkdir(parents=True, mode=0o700, exist_ok=True)
            directory.chmod(0o700)
        marker = self.profile_dir / "DevToolsActivePort"
        if marker.is_symlink():
            raise CdpProtocolError("Dedicated debugger marker must not be a symlink")
        previous = None
        with suppress(FileNotFoundError, UnicodeError):
            previous = marker.read_text(encoding="ascii")
        self._process = subprocess.Popen(
            [
                str(self.binary.path),
                f"--user-data-dir={self.profile_dir}",
                "--remote-debugging-port=0",
                "--no-first-run",
                "--no-default-browser-check",
                "about:blank",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        try:
            port, endpoint = _debug_endpoint(marker, self._process, timeout, previous)
            self._ws = LoopbackWebSocket.connect(port, endpoint)
            self.call(
                "Browser.setDownloadBehavior",
                {
                    "behavior": "allowAndName",
                    "downloadPath": str(self.download_dir),
                    "eventsEnabled": True,
                },
            )
        except (OSError, ValueError):
            self.close()
            raise

    def _receive(self, deadline: float) -> dict[str, Any]:
        if self._ws is None:
            raise CdpProtocolError("Debugger is disconnected")
        message = json.loads(self._ws.receive_text(deadline))
        if not isinstance(message, dict):
            raise CdpProtocolError("Invalid debugger message")
        if "method" in message:
            self.events.append(message)
        return message

    def call(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        *,
        session_id: str | None = None,
        timeout: float = 5.0,
    ) -> dict[str, Any]:
        if self._ws is None:
            raise CdpProtocolError("Debugger is disconnected")
        self._sequence += 1
        request: dict[str, Any] = {"id": self._sequence, "method": method, "params": params or {}}
        if session_id is not None:
            request["sessionId"] = session_id
        self._ws.send_text(json.dumps(request))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            message = self._receive(deadline)
            if message.get("id") == self._sequence:
                if "error" in message:
                    raise CdpCommandError(f"Debugger refused {method}")
                result = message.get("result")
                if isinstance(result, dict):
                    return result
                raise CdpProtocolError(f"Invalid response to {method}")
        raise TimeoutError(f"Debugger timed out during {method}")

    def poll(self, timeout: float) -> None:
        with suppress(TimeoutError):
            self._receive(time.monotonic() + timeout)

    def create_target(self) -> str:
        return str(
            self.call("Target.createTarget", {"url": "about:blank", "background": True})["targetId"]
        )

    def attach(self, target_id: str, *, capture: bool = True) -> CdpSession:
        result = self.call("Target.attachToTarget", {"targetId": target_id, "flatten": True})
        return CdpSession(self, str(result["sessionId"]), capture=capture)

    def activate_target(self, target_id: str) -> None:
        self.call("Target.activateTarget", {"targetId": target_id})

    def close_target(self, target_id: str) -> None:
        with suppress(CdpCommandError):
            self.call("Target.closeTarget", {"targetId": target_id})

    def _completed_downloads(self, frames: set[str], downloads: set[str]) -> list[bytes]:
        completed = []
        for _ in range(len(self.events)):
            event = self.events.popleft()
            params = event.get("params", {})
            guid = params.get("guid")
            if not isinstance(guid, str) or not _GUID.fullmatch(guid):
                self.events.append(event)
                continue
            method = event.get("method")
            if method == "Browser.downloadWillBegin" and params.get("frameId") in frames:
                downloads.add(guid)
            if method == "Browser.downloadProgress" and guid in downloads:
                if params.get("state") == "completed":
                    downloads.discard(guid)
                    if data := self._read_download(guid):
                        completed.append(data)
                elif params.get("state") == "canceled":
                    downloads.discard(guid)
        return completed

    def _read_download(self, guid: str) -> bytes | None:
        path = self.download_dir / guid
        try:
            with path.open("rb") as stream:
                data = stream.read(MAX_PDF_BYTES + 1)
            return data if len(data) <= MAX_PDF_BYTES else None
        except OSError:
            return None
        finally:
            path.unlink(missing_ok=True)

    def close(self) -> None:
        if self._ws is not None:
            with suppress(OSError):
                self.call("Browser.close", timeout=1)
            self._ws.close()
            self._ws = None
        process, self._process = self._process, None
        if process is not None and process.poll() is None:
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        self.events.clear()


class CdpSession:
    def __init__(self, browser: CdpBrowser, session_id: str, *, capture: bool = True) -> None:
        self.browser = browser
        self.session_id = session_id
        self._frames: set[str] = set()
        self._requests: set[str] = set()
        self._downloads: set[str] = set()
        self.call("Page.enable")
        if not capture:
            return
        self.call(
            "Network.enable",
            {"maxTotalBufferSize": MAX_PDF_BYTES, "maxResourceBufferSize": MAX_PDF_BYTES},
        )
        tree = self.call("Page.getFrameTree")
        self._frames.add(str(tree["frameTree"]["frame"]["id"]))

    def call(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        return self.browser.call(method, params, session_id=self.session_id)

    def navigate(self, url: str) -> None:
        result = self.call("Page.navigate", {"url": url})
        if frame := result.get("frameId"):
            self._frames.add(str(frame))

    def evaluate(self, expression: str, *, await_promise: bool = False) -> Any:
        result = self.call(
            "Runtime.evaluate",
            {
                "expression": expression,
                "returnByValue": True,
                "awaitPromise": await_promise,
            },
        )
        if "exceptionDetails" in result:
            raise CdpCommandError("Page script could not be evaluated")
        return result.get("result", {}).get("value")

    def _network_pdfs(self) -> list[bytes]:
        bodies = []
        events = self.browser.events
        for _ in range(len(events)):
            event = events.popleft()
            if event.get("sessionId") != self.session_id:
                events.append(event)
                continue
            method, params = event.get("method"), event.get("params", {})
            request = str(params.get("requestId", ""))
            if method == "Page.frameAttached":
                self._frames.add(str(params.get("frameId")))
            if (
                method == "Network.responseReceived"
                and params.get("response", {}).get("mimeType", "").lower() == "application/pdf"
            ):
                self._requests.add(request)
            if (
                method in {"Network.loadingFinished", "Network.loadingFailed"}
                and request in self._requests
            ):
                self._requests.discard(request)
                if (
                    method == "Network.loadingFinished"
                    and params.get("encodedDataLength", 0) <= MAX_PDF_BYTES
                ):
                    with suppress(CdpCommandError):
                        result = self.call("Network.getResponseBody", {"requestId": request})
                        if result.get("base64Encoded"):
                            bodies.append(base64.b64decode(result["body"], validate=True))
        return bodies

    def wait_for_download(
        self, timeout: float, checkpoint: Callable[[], None]
    ) -> tuple[bytes, ...]:
        deadline = time.monotonic() + timeout
        while True:
            checkpoint()
            bodies = self._network_pdfs() + self.browser._completed_downloads(
                self._frames, self._downloads
            )
            if bodies:
                return tuple(item for item in bodies if len(item) <= MAX_PDF_BYTES)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return ()
            self.browser.poll(min(remaining, 0.2))
