import os
from collections.abc import Collection, Mapping
from dataclasses import replace

import yaml

from litgleaner.domain.errors import ConfigError, InvalidRequest
from litgleaner.infra.config import AdapterConfig, LoadedConfig, SourcesFile
from litgleaner.infra.model_settings import _atomic_write, _read_optional
from litgleaner.ports.secrets import SecretStore
from litgleaner.ports.source_settings import SourceItemView, SourceSettingsView

CONTACT_EMAIL_ENV = "LITGLEANER_CONTACT_EMAIL"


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
        reason: str | None = None
        if missing:
            reason = f"缺少密钥：{', '.join(missing)}"
        elif item.enabled and name not in active:
            reason = "本地依赖或数据目录未就绪，已跳过"
        items.append(
            SourceItemView(
                name=name,
                adapter=item.adapter,
                enabled=item.enabled,
                active=name in active,
                missing_credentials=missing,
                reason=reason,
            )
        )
    return SourceSettingsView(tuple(items), bool(os.environ.get(CONTACT_EMAIL_ENV)))


class SourceConfigFile:
    def __init__(self, config: LoadedConfig) -> None:
        self.config = config
        self.path = config.settings_dir / "sources.yaml"
        self._expected = _read_optional(self.path)

    def prepare(self, base: LoadedConfig, updates: Mapping[str, bool]) -> LoadedConfig:
        if not updates:
            raise InvalidRequest("没有需要保存的数据源变更")
        unknown = set(updates) - set(base.sources)
        if unknown:
            raise InvalidRequest(f"未知的数据源：{', '.join(sorted(unknown))}")
        merged: dict[str, AdapterConfig] = dict(base.sources)
        for name, flag in updates.items():
            current = merged[name]
            if flag and current.adapter == "rss":
                feeds = current.options.get("feeds")
                if isinstance(feeds, list) and any(
                    isinstance(f, Mapping) and "example.org" in str(f.get("url", "")) for f in feeds
                ):
                    raise InvalidRequest(
                        "请先在 sources.yaml 中把 academic_rss 的示例地址换成真实订阅地址"
                    )
            merged[name] = current.model_copy(update={"enabled": flag})
        return replace(base, sources=merged)

    def commit(self, candidate: LoadedConfig) -> None:
        current = _read_optional(self.path)
        if current != self._expected:
            raise InvalidRequest("source_settings_changed_on_disk")
        dumped = SourcesFile(sources=candidate.sources).model_dump(mode="json")
        content = yaml.safe_dump(dumped, allow_unicode=True, sort_keys=False).encode("utf-8")
        try:
            if current is not None:
                _atomic_write(self.path.with_suffix(".yaml.bak"), current)
            _atomic_write(self.path, content)
        except OSError:
            raise ConfigError("source_settings_save_failed") from None
        self._expected, self.config = content, candidate
