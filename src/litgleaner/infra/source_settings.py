import os
from collections.abc import Collection, Mapping
from dataclasses import replace

from litgleaner.domain.errors import ConfigError, InvalidRequest
from litgleaner.infra.config import AdapterConfig, LoadedConfig, SourcesFile
from litgleaner.infra.config_overlay import LocalOverlay
from litgleaner.ports.secrets import SecretStore
from litgleaner.ports.source_settings import SourceItemView, SourceSettingsView

CONTACT_EMAIL_ENV = "LITGLEANER_CONTACT_EMAIL"


def _rss_unconfigured(item: AdapterConfig) -> bool:
    if item.adapter != "rss":
        return False
    feeds = item.options.get("feeds")
    if not isinstance(feeds, list) or not feeds:
        return True
    return any(isinstance(f, Mapping) and "example.org" in str(f.get("url", "")) for f in feeds)


def sources_view(
    config: LoadedConfig,
    secrets: SecretStore,
    active_names: Collection[str],
) -> SourceSettingsView:
    active = set(active_names)
    items: list[SourceItemView] = []
    for name, item in config.sources.items():
        if item.adapter.startswith("fake_"):
            continue
        missing = tuple(env for env in item.credentials_env if not secrets.get(env))
        rss_blocked = _rss_unconfigured(item)
        reason: str | None = None
        if missing:
            reason = f"缺少密钥：{', '.join(missing)}"
        elif rss_blocked:
            reason = "尚未配置真实 RSS 订阅地址"
        elif item.enabled and name not in active:
            reason = "本地依赖或数据目录未就绪，已跳过"
        items.append(
            SourceItemView(
                name=name,
                adapter=item.adapter,
                enabled=item.enabled,
                active=name in active,
                missing_credentials=missing,
                can_enable=not missing and not rss_blocked,
                reason=reason,
            )
        )
    return SourceSettingsView(tuple(items), bool(os.environ.get(CONTACT_EMAIL_ENV)))


class SourceConfigFile:
    def __init__(self, config: LoadedConfig) -> None:
        self.config = config
        self.overlay = LocalOverlay.for_stem(
            config.settings_dir,
            "sources",
            "source_settings_read_failed",
            "source_settings_changed_on_disk",
            base_dir=config.base_dir,
        )
        self.path = self.overlay.path

    def prepare(
        self, base: LoadedConfig, updates: Mapping[str, bool], secrets: SecretStore
    ) -> LoadedConfig:
        if not updates:
            raise InvalidRequest("没有需要保存的数据源变更")
        unknown = set(updates) - set(base.sources)
        if unknown:
            raise InvalidRequest(f"未知的数据源：{', '.join(sorted(unknown))}")
        merged: dict[str, AdapterConfig] = dict(base.sources)
        for name, flag in updates.items():
            current = merged[name]
            if flag:
                missing = tuple(env for env in current.credentials_env if not secrets.get(env))
                if missing:
                    raise InvalidRequest(f"启用 {name} 前请先配置环境变量：{', '.join(missing)}")
                if _rss_unconfigured(current):
                    raise InvalidRequest("启用订阅源前请先配置真实 RSS 地址")
            merged[name] = current.model_copy(update={"enabled": flag})
        return replace(base, sources=merged)

    def commit(self, candidate: LoadedConfig) -> None:
        self.overlay.check_unchanged()
        try:
            self.overlay.write_model(SourcesFile(sources=candidate.sources))
        except OSError:
            raise ConfigError("source_settings_save_failed") from None
        self.config = candidate
