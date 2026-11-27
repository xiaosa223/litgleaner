"""The local browser task channel."""

from dataclasses import dataclass
from enum import Enum
from typing import Literal, Protocol


@dataclass(frozen=True)
class BrowserTask:
    task_id: str
    paper_id: str
    doi: str
    title: str
    target_url: str


@dataclass(frozen=True)
class BrowserTaskOutcome:
    status: Literal["ok", "attention", "not_found"]
    content: bytes | None = None
    reason: str | None = None


@dataclass(frozen=True)
class BrowserBridgeStatus:
    paired: bool
    connected: bool
    client_label: str | None
    last_seen_at: str | None
    active_paper_id: str | None
    attention_reason: str | None
    proxy_url_template: str | None
    wait_when_disconnected: bool


class BrowserBridge(Protocol):
    def fetch_pdf(
        self, paper_id: str, doi: str, title: str, *, timeout_seconds: float = 120.0
    ) -> BrowserTaskOutcome: ...
    def poll_next(
        self, wait_seconds: float, *, client_label: str | None = None
    ) -> tuple[BrowserTask | None, bool]: ...
    def get_task(self, task_id: str) -> BrowserTask | None: ...
    def complete_pdf(self, task_id: str, content: bytes) -> bool: ...
    def fail_task(
        self, task_id: str, *, status: Literal["attention", "not_found"], reason: str
    ) -> bool: ...
    def request_focus(self) -> bool: ...
    def status(self) -> BrowserBridgeStatus: ...
    def configure(
        self,
        *,
        proxy_url_template: str | None = ...,
        wait_when_disconnected: bool | None = ...,
    ) -> BrowserBridgeStatus: ...
    def attach_service(self, base_url: str, instance_id: str) -> None: ...
    def pairing_info(self) -> tuple[str, str, str] | None: ...
    def verify_token(self, token: str | None) -> bool: ...


@dataclass(frozen=True)
class AcademicSchoolEntry:
    name: str
    province: str
    host: str
    school_type: str


@dataclass(frozen=True)
class AcademicBrowserStatus:
    available: bool
    browser_name: str | None
    running: bool
    profile_dir: str
    institution: str | None
    school: str | None
    webvpn_host: str | None
    ezproxy_prefix: str | None
    carsi_enabled: bool
    auto_launch: bool
    active_paper_id: str | None
    attention_reason: str | None


class AcademicSetting(Enum):
    UNCHANGED = "unchanged"


AcademicPortal = Literal["portal", "carsi", "webvpn", "focus"]


class AcademicBrowser(Protocol):
    def fetch_pdf(
        self, paper_id: str, doi: str, title: str, *, timeout_seconds: float = 120.0
    ) -> BrowserTaskOutcome: ...
    def open_portal(self, target: AcademicPortal = "portal") -> bool: ...
    def status(self) -> AcademicBrowserStatus: ...
    def configure(
        self,
        *,
        institution: str | AcademicSetting | None = AcademicSetting.UNCHANGED,
        school: str | AcademicSetting | None = AcademicSetting.UNCHANGED,
        webvpn_host: str | AcademicSetting | None = AcademicSetting.UNCHANGED,
        ezproxy_prefix: str | AcademicSetting | None = AcademicSetting.UNCHANGED,
        carsi_enabled: bool | None = None,
        auto_launch: bool | None = None,
    ) -> AcademicBrowserStatus: ...
    def search_schools(self, query: str, *, limit: int = 20) -> tuple[AcademicSchoolEntry, ...]: ...
    def close(self) -> None: ...
