from dataclasses import replace

from pydantic import ValidationError

from litgleaner.domain.errors import ConfigError, InvalidRequest
from litgleaner.domain.language import normalize_language_tag
from litgleaner.infra.app_overlay import app_overlay
from litgleaner.infra.config import AppSettings, LoadedConfig
from litgleaner.ports.source_settings import LanguageSettingsView


class LanguageConfigFile:
    def __init__(self, config: LoadedConfig) -> None:
        self._directory = config.settings_dir

    def save(self, config: LoadedConfig, ui: str, reading: str) -> LoadedConfig:
        if ui not in ("zh-CN", "en"):
            raise InvalidRequest("language_ui_invalid")
        try:
            tag = normalize_language_tag(reading)
        except ValueError:
            raise InvalidRequest("language_reading_invalid") from None
        with app_overlay(
            self._directory,
            "language_settings_read_failed",
            "language_settings_changed_on_disk",
            base_dir=self._directory,
        ) as overlay:
            settings = overlay.load()
            settings["language"] = {"ui": ui, "reading": tag}
            try:
                app = AppSettings.model_validate(settings)
            except ValidationError:
                raise InvalidRequest("language_settings_invalid") from None
            try:
                overlay.write(settings)
            except OSError:
                raise ConfigError("language_settings_save_failed") from None
        return replace(config, app=config.app.model_copy(update={"language": app.language}))


def language_view(config: LoadedConfig) -> LanguageSettingsView:
    return LanguageSettingsView(config.app.language.ui, config.app.language.reading)
