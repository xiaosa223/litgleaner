from litgleaner.infra.config import LoadedConfig
from litgleaner.infra.data_dir_settings import DataDirSettings
from litgleaner.infra.update_check import UpdateCheck
from litgleaner.ports.app_settings import DataDirView, VersionSettingsView


class LocalAppPreferences:
    def __init__(self, config: LoadedConfig, *, update_check: UpdateCheck | None = None) -> None:
        self._version = update_check or UpdateCheck(config.settings_dir, base_dir=config.base_dir)
        self._data = DataDirSettings(config)

    def version_view(self, *, refresh: bool = False) -> VersionSettingsView:
        return self._version.view(refresh=refresh)

    def save_version(self, enabled: bool) -> VersionSettingsView:
        return self._version.save(enabled)

    def data_dir_view(self) -> DataDirView:
        return self._data.view()

    def save_data_dir(self, path: str, *, copy_existing: bool) -> DataDirView:
        return self._data.save(path, copy_existing=copy_existing)
