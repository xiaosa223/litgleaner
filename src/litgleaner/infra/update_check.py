import re
import threading
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import httpx

from litgleaner.infra.app_overlay import app_overlay
from litgleaner.ports.app_settings import VersionSettingsView

LATEST_RELEASE_URL = "https://api.github.com/repos/xiaosa223/litgleaner/releases/latest"


def installed_version() -> str:
    try:
        return version("litgleaner")
    except PackageNotFoundError:
        return "0.1.0"


def _semver(text: str) -> tuple[int, int, int] | None:
    match = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)(?:\+[\w.-]+)?", text)
    return (int(match[1]), int(match[2]), int(match[3])) if match else None


class UpdateCheck:
    def __init__(
        self,
        settings_dir: Path,
        *,
        base_dir: Path | None = None,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        current_version: str | None = None,
    ) -> None:
        self._settings_dir, self._base_dir = settings_dir, base_dir
        self._transport, self._clock = transport, clock
        self._version = current_version or installed_version()
        self._cached: VersionSettingsView | None = None
        self._checked: datetime | None = None
        self._lock = threading.RLock()

    def _enabled(self) -> bool:
        with app_overlay(
            self._settings_dir,
            "无法读取更新设置",
            "更新设置已变化，请刷新",
            base_dir=self._base_dir,
        ) as overlay:
            configured = overlay.load().get("update_check", {})
        return isinstance(configured, dict) and configured.get("enabled") is True

    def view(self, *, refresh: bool = False) -> VersionSettingsView:
        with self._lock:
            if not self._enabled():
                return VersionSettingsView(self._version, False)
            now = self._clock()
            if (
                not refresh
                and self._cached is not None
                and self._checked is not None
                and timedelta(0) <= now - self._checked < timedelta(hours=24)
            ):
                return self._cached
            self._cached = self._query(now)
            self._checked = now
            return self._cached

    def save(self, enabled: bool) -> VersionSettingsView:
        with self._lock:
            with app_overlay(
                self._settings_dir,
                "无法读取更新设置",
                "更新设置已变化，请刷新",
                base_dir=self._base_dir,
            ) as overlay:
                full = overlay.load()
                full["update_check"] = {"enabled": enabled}
                overlay.write(full)
            return self.view()

    def _query(self, now: datetime) -> VersionSettingsView:
        checked = now.isoformat()
        try:
            with httpx.Client(
                transport=self._transport,
                timeout=3.0,
                headers={"Accept": "application/vnd.github+json"},
            ) as client:
                response = client.get(LATEST_RELEASE_URL)
                response.raise_for_status()
                release = response.json()
            if not isinstance(release, dict) or release.get("prerelease") or release.get("draft"):
                raise ValueError("not a stable release")
            tag, url = release.get("tag_name"), release.get("html_url")
            if not isinstance(tag, str) or _semver(tag) is None:
                raise ValueError("invalid version")
            if not isinstance(url, str) or not url.startswith(
                "https://github.com/xiaosa223/litgleaner/releases/"
            ):
                raise ValueError("invalid release URL")
            latest, current = _semver(tag), _semver(self._version)
            available = latest is not None and current is not None and latest > current
            return VersionSettingsView(self._version, True, tag, available, url, checked)
        except (httpx.HTTPError, ValueError):
            return VersionSettingsView(
                self._version, True, checked_at=checked, error="暂时无法检查更新，请稍后重试"
            )
