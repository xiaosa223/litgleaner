import threading
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path
from typing import Any, Protocol

from litgleaner.domain.errors import ConfigError, InvalidRequest, LitGleanerError
from litgleaner.infra.app_overlay import app_overlay
from litgleaner.infra.config import AdapterConfig, AppSettings, LoadedConfig
from litgleaner.ports.extensions import LibrarySettingsView
from litgleaner.ports.library import ReferenceLibrary


class ZoteroConnection(ReferenceLibrary, Protocol):
    @property
    def collection_name(self) -> str: ...
    def probe(self) -> str: ...
    def authorize(self) -> str: ...
    def close(self) -> None: ...


WriterFactory = Callable[[Mapping[str, Any]], ZoteroConnection]


def _writer(config: LoadedConfig, factory: WriterFactory) -> ZoteroConnection:
    library = config.app.library
    if library is None or library.adapter != "zotero_local":
        raise ConfigError("library 不是 zotero_local")
    return factory(library.options)


def authorize_zotero(
    config: LoadedConfig, factory: WriterFactory, save_key: Callable[[str], Path]
) -> Path:
    writer = _writer(config, factory)
    try:
        key = writer.authorize()
    finally:
        writer.close()
    return save_key(key)


def zotero_status(
    config: LoadedConfig, factory: WriterFactory, read_key: Callable[[], str | None]
) -> list[str]:
    writer = _writer(config, factory)
    try:
        writer.probe()
        lines = ["Zotero 正在运行，本地 API 已开启"]
        lines.append("已授权" if read_key() else "未授权：运行 litgleaner zotero authorize")
        lines.append(f"目标分组：{writer.collection_name}（第一次写入时自动创建）")
        return lines
    finally:
        writer.close()


class ZoteroSettings:
    def __init__(
        self,
        config: LoadedConfig,
        *,
        factory: WriterFactory,
        read_key: Callable[[], str | None],
        save_key: Callable[[str], Path],
    ) -> None:
        self._config = config
        self._lock = threading.RLock()
        self._initial_zotero = (
            config.app.library is not None and config.app.library.adapter == "zotero_local"
        )
        self._library: ReferenceLibrary | None = None
        self._factory, self._read_key, self._save_key = factory, read_key, save_key
        self._refresh()

    def manages_library(self) -> bool:
        with self._lock:
            return self._initial_zotero or (
                self._config.app.library is not None
                and self._config.app.library.adapter == "zotero_local"
            )

    def _refresh(self) -> None:
        library = self._config.app.library
        if library and library.enabled and library.adapter == "zotero_local":
            self._library = _writer(self._config, self._factory)
        elif library is None or library.adapter == "zotero_local":
            self._library = None

    def current_library(self) -> ReferenceLibrary | None:
        with self._lock:
            return self._library

    def principle_enabled(self) -> bool:
        with self._lock:
            return self._config.app.principle.enabled

    def _save(self, key: str, value: object) -> None:
        with app_overlay(
            self._config.settings_dir,
            "设置读取失败",
            "设置已被外部修改",
            base_dir=self._config.base_dir,
        ) as overlay:
            full = overlay.load()
            full[key] = value
            candidate = AppSettings.model_validate(full)
            overlay.write_model(candidate)
            self._config = replace(self._config, app=candidate)

    def save_principle(self, enabled: bool) -> bool:
        with self._lock:
            self._save("principle", {"enabled": enabled})
            return self.principle_enabled()

    def library_view(self) -> LibrarySettingsView:
        with self._lock:
            item = self._config.app.library
            configured = item is not None and item.adapter == "zotero_local"
            options = item.options if configured and item else {}
            running, detail = False, None
            if configured:
                writer = _writer(self._config, self._factory)
                try:
                    writer.probe()
                    running = True
                except LitGleanerError:
                    detail = "请打开 Zotero 并启用本地 API"
                finally:
                    writer.close()
            return LibrarySettingsView(
                configured,
                bool(configured and item and item.enabled),
                running,
                bool(self._read_key()),
                str(options.get("collection") or "拾穗"),
                bool(options.get("attach_pdf", True)),
                detail,
            )

    def save_library(self, enabled: bool, collection: str | None) -> LibrarySettingsView:
        with self._lock:
            if collection is not None and (not collection.strip() or len(collection) > 200):
                raise InvalidRequest("分组名称无效")
            item = self._config.app.library or AdapterConfig(adapter="zotero_local")
            if item.adapter != "zotero_local":
                raise InvalidRequest("当前文献库不是本地连接")
            options = dict(item.options)
            if collection is not None:
                options["collection"] = collection.strip()
            self._save(
                "library", {**item.model_dump(mode="json"), "enabled": enabled, "options": options}
            )
            self._refresh()
            return self.library_view()

    def authorize_library(self) -> LibrarySettingsView:
        with self._lock:
            authorize_zotero(self._config, self._factory, self._save_key)
            self._refresh()
            return self.library_view()
