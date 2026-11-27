from collections.abc import Mapping
from copy import deepcopy
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ValidationError

from litgleaner.domain.errors import ConfigError, InvalidRequest
from litgleaner.infra.atomic_file import read_optional, write_with_backup

Layer = dict[str, Any]


def merge_layers(base: Mapping[str, Any], local: Mapping[str, Any]) -> Layer:
    merged: Layer = deepcopy(dict(base))
    for key, value in local.items():
        current = merged.get(key)
        if isinstance(current, dict) and isinstance(value, Mapping):
            merged[key] = {**current, **deepcopy(dict(value))}
        else:
            merged[key] = deepcopy(value)
    return merged


def overlay_diff(base: Mapping[str, Any], full: Mapping[str, Any]) -> Layer:
    diff: Layer = {}
    for key, value in full.items():
        current = base.get(key)
        if isinstance(current, Mapping) and isinstance(value, Mapping):
            changed = {name: item for name, item in value.items() if current.get(name) != item}
            if changed:
                diff[key] = deepcopy(changed)
        elif current != value:
            diff[key] = deepcopy(value)
    return diff


def _read_mapping(path: Path, error_code: str) -> Layer:
    raw = read_optional(path, error_code)
    if raw is None:
        return {}
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as error:
        raise ConfigError(f"配置文件 {path} 格式错误：{error}") from error
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"配置文件 {path} 的顶层必须是映射")
    return data


def load_layers(base: Path, local: Path, read_error: str) -> Layer:
    return merge_layers(_read_mapping(base, read_error), _read_mapping(local, read_error))


def load_layered_model[ModelT: BaseModel](
    directory: Path, stem: str, model: type[ModelT], *, base_dir: Path | None = None
) -> ModelT:
    base = (base_dir or directory) / f"{stem}.yaml"
    local = directory / f"{stem}.local.yaml"
    layers = load_layers(base, local, f"无法读取配置 {stem}")
    try:
        return model.model_validate(layers)
    except ValidationError as error:
        raise ConfigError(f"配置 {base} 合并 {local} 后校验失败：\n{error}") from error


class LocalOverlay:
    """基底配置只读；界面保存只写本机覆盖文件（ADR 0034）。"""

    @classmethod
    def for_stem(
        cls,
        directory: Path,
        stem: str,
        read_error: str,
        changed_error: str,
        *,
        base_dir: Path | None = None,
    ) -> "LocalOverlay":
        return cls(
            (base_dir or directory) / f"{stem}.yaml",
            directory / f"{stem}.local.yaml",
            read_error,
            changed_error,
        )

    def __init__(self, base: Path, path: Path, read_error: str, changed_error: str) -> None:
        self.base_path, self.path = base, path
        self._read_error, self._changed_error = read_error, changed_error
        self._expected = read_optional(path, read_error)

    def base(self) -> Layer:
        return _read_mapping(self.base_path, self._read_error)

    def load(self) -> Layer:
        return load_layers(self.base_path, self.path, self._read_error)

    def check_unchanged(self) -> bytes | None:
        current = read_optional(self.path, self._read_error)
        if current != self._expected:
            raise InvalidRequest(self._changed_error)
        return current

    def write(self, full: Mapping[str, Any], base: Mapping[str, Any] | None = None) -> None:
        previous = self.check_unchanged()
        diff = overlay_diff(self.base() if base is None else base, full)
        content = yaml.safe_dump(diff, allow_unicode=True).encode("utf-8")
        write_with_backup(self.path, content, previous)
        self._expected = content

    def write_model(self, candidate: BaseModel) -> None:
        normalized = type(candidate).model_validate(self.base()).model_dump(mode="json")
        self.write(candidate.model_dump(mode="json"), normalized)
