"""Persisted pairing and a single in-memory browser task channel."""

import hmac
import json
import os
import secrets
import tempfile
import threading
import time
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from string import Formatter
from typing import Literal
from urllib.parse import quote, urlsplit

from litgleaner.domain.errors import InvalidRequest
from litgleaner.ports.browser_bridge import BrowserBridgeStatus, BrowserTask, BrowserTaskOutcome

_UNCHANGED = object()


@dataclass(frozen=True)
class _Pairing:
    token: str
    paired: bool = False
    proxy_url_template: str | None = None
    wait_when_disconnected: bool = False
    base_url: str | None = None
    instance_id: str | None = None
    updated_at: str | None = None


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _target(doi: str, template: str | None) -> str:
    doi_url = f"https://doi.org/{quote(doi, safe='/')}"
    return (
        template.format(url=quote(doi_url, safe=""), doi=quote(doi, safe=""))
        if template
        else doi_url
    )


def _validate_template(template: str) -> None:
    try:
        fields = [item[1:] for item in Formatter().parse(template) if item[1] is not None]
        url = urlsplit(template)
        host = url.netloc
        port = url.port
        if (
            ("{url}" in template or "{doi}" in template)
            and fields
            and all(field in {("url", "", None), ("doi", "", None)} for field in fields)
            and url.scheme == "https"
            and url.hostname
            and url.username is None
            and port != 0
            and "{" not in host
            and "}" not in host
            and not any(char.isspace() or char == "\\" for char in template)
        ):
            return
    except ValueError:
        pass
    raise InvalidRequest("学校代理模板须为无账号密码的 HTTPS 地址，并包含 {url} 或 {doi}")


def _load_pairing(path: Path) -> _Pairing:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return _Pairing(secrets.token_urlsafe(32))
    template = data.get("proxy_url_template")
    if template is not None:
        _validate_template(template)
    return _Pairing(
        token=data["token"],
        paired=data.get("paired", False),
        proxy_url_template=template,
        wait_when_disconnected=data.get("wait_when_disconnected", False),
    )


class LocalBrowserBridge:
    def __init__(
        self,
        data_dir: Path,
        *,
        min_interval_seconds: float = 5.0,
        liveness_seconds: float = 45.0,
    ) -> None:
        self.bridge_file = data_dir / "browser-bridge.json"
        self._pairing = _load_pairing(self.bridge_file)
        self._condition = threading.Condition()
        self._channel = threading.Lock()
        self._interval = min_interval_seconds
        self._liveness = liveness_seconds
        self._last_poll: float | None = None
        self._last_seen_at: str | None = None
        self._client_label: str | None = None
        self._next_task_at = 0.0
        self._task: BrowserTask | None = None
        self._dispatched = False
        self._outcome: BrowserTaskOutcome | None = None
        self._attention: str | None = None
        self._focus = False

    def _save(self, pairing: _Pairing) -> None:
        pairing = replace(pairing, updated_at=_now())
        target = self.bridge_file
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(dir=target.parent, prefix=".browser-bridge-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(asdict(pairing), handle)
            os.replace(temporary, target)
        finally:
            Path(temporary).unlink(missing_ok=True)
        self._pairing = pairing

    def attach_service(self, base_url: str, instance_id: str) -> None:
        with self._condition:
            self._save(replace(self._pairing, base_url=base_url, instance_id=instance_id))

    def pairing_info(self) -> tuple[str, str, str] | None:
        with self._condition:
            state = self._pairing
            if state.base_url and state.instance_id:
                return state.base_url, state.token, state.instance_id
            return None

    def verify_token(self, token: str | None) -> bool:
        return token is not None and hmac.compare_digest(
            token.encode(), self._pairing.token.encode()
        )

    def _connected(self) -> bool:
        return self._last_poll is not None and time.monotonic() - self._last_poll < self._liveness

    def status(self) -> BrowserBridgeStatus:
        with self._condition:
            return BrowserBridgeStatus(
                self._pairing.paired,
                self._connected(),
                self._client_label,
                self._last_seen_at,
                self._task.paper_id if self._task else None,
                self._attention,
                self._pairing.proxy_url_template,
                self._pairing.wait_when_disconnected,
            )

    def configure(
        self,
        *,
        proxy_url_template: str | object | None = _UNCHANGED,
        wait_when_disconnected: bool | None = None,
    ) -> BrowserBridgeStatus:
        with self._condition:
            state = self._pairing
            if isinstance(proxy_url_template, str):
                _validate_template(proxy_url_template)
                state = replace(state, proxy_url_template=proxy_url_template)
            elif proxy_url_template is None:
                state = replace(state, proxy_url_template=None)
            if wait_when_disconnected is not None:
                state = replace(state, wait_when_disconnected=wait_when_disconnected)
            if state != self._pairing:
                self._save(state)
            return self.status()

    def poll_next(
        self, wait_seconds: float, *, client_label: str | None = None
    ) -> tuple[BrowserTask | None, bool]:
        with self._condition:
            if not self._pairing.paired:
                self._save(replace(self._pairing, paired=True))
            self._last_poll = time.monotonic()
            self._last_seen_at = _now()
            self._client_label = client_label
            self._condition.wait_for(
                lambda: self._focus or (self._task is not None and not self._dispatched),
                timeout=min(wait_seconds, 25.0),
            )
            task = None if self._dispatched else self._task
            if task is not None:
                self._dispatched = True
            focus, self._focus = self._focus, False
            return task, focus

    def request_focus(self) -> bool:
        with self._condition:
            if not self._connected():
                return False
            self._focus = True
            self._condition.notify_all()
            return True

    def _offline_outcome(self) -> BrowserTaskOutcome | None:
        if self._connected():
            return None
        if self._pairing.paired or self._pairing.wait_when_disconnected:
            self._attention = "disconnected"
            return BrowserTaskOutcome("attention", reason="disconnected")
        return BrowserTaskOutcome("not_found", reason="unpaired")

    def fetch_pdf(
        self, paper_id: str, doi: str, title: str, *, timeout_seconds: float = 120.0
    ) -> BrowserTaskOutcome:
        with self._condition:
            if offline := self._offline_outcome():
                return offline
        with self._channel, self._condition:
            self._condition.wait_for(
                lambda: time.monotonic() >= self._next_task_at,
                timeout=max(0.0, self._next_task_at - time.monotonic()),
            )
            if offline := self._offline_outcome():
                return offline
            target = _target(doi, self._pairing.proxy_url_template)
            self._task = BrowserTask(secrets.token_urlsafe(24), paper_id, doi, title, target)
            self._dispatched = False
            self._outcome = None
            self._attention = None
            self._condition.notify_all()
            self._condition.wait_for(lambda: self._outcome is not None, timeout=timeout_seconds)
            outcome = self._outcome or BrowserTaskOutcome("attention", reason="timeout")
            self._task = None
            self._outcome = None
            self._attention = outcome.reason if outcome.status == "attention" else None
            self._next_task_at = time.monotonic() + self._interval
            return outcome

    def get_task(self, task_id: str) -> BrowserTask | None:
        with self._condition:
            task = self._task
            return task if task and task.task_id == task_id and self._outcome is None else None

    def _finish(self, task_id: str, outcome: BrowserTaskOutcome) -> bool:
        with self._condition:
            if self.get_task(task_id) is None:
                return False
            self._outcome = outcome
            self._condition.notify_all()
            return True

    def complete_pdf(self, task_id: str, content: bytes) -> bool:
        return self._finish(task_id, BrowserTaskOutcome("ok", content))

    def fail_task(
        self, task_id: str, *, status: Literal["attention", "not_found"], reason: str
    ) -> bool:
        return self._finish(task_id, BrowserTaskOutcome(status, reason=reason))
