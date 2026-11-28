from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class VersionSettingsView:
    current_version: str
    check_enabled: bool
    latest_version: str | None = None
    update_available: bool = False
    release_url: str | None = None
    checked_at: str | None = None
    error: str | None = None


@dataclass(frozen=True)
class DataDirView:
    current_path: str
    configured_path: str | None
    default_path: str
    restart_required: bool = False


class AppPreferences(Protocol):
    def version_view(self, *, refresh: bool = False) -> VersionSettingsView: ...
    def save_version(self, enabled: bool) -> VersionSettingsView: ...
    def data_dir_view(self) -> DataDirView: ...
    def save_data_dir(self, path: str, *, copy_existing: bool) -> DataDirView: ...
