"""读取单个配置文件并按模型校验，错误指出是哪个文件。"""

import json
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from litgleaner.domain.base import FrozenModel
from litgleaner.domain.errors import ConfigError
from litgleaner.domain.topic import Topic


def topic_aliases(data: Any) -> Any:
    if not isinstance(data, dict) or not isinstance(data.get("seeds"), dict):
        return data
    seeds = dict(data["seeds"])
    if "zotero_collection" in seeds:
        alias = seeds.pop("zotero_collection")
        if seeds.get("collection") is not None and seeds["collection"] != alias:
            raise ConfigError("seeds.collection 与 zotero_collection 冲突")
        seeds["collection"] = alias
    return {**data, "seeds": seeds}


def read_config_file(path: Path) -> Any:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        raise ConfigError(f"无法读取配置文件 {path}：{error}") from error
    try:
        return json.loads(text) if path.suffix == ".json" else yaml.safe_load(text)
    except (json.JSONDecodeError, yaml.YAMLError) as error:
        raise ConfigError(f"配置文件 {path} 格式错误：{error}") from error


def load_config_file[ModelT: FrozenModel](path: Path, model: type[ModelT]) -> ModelT:
    try:
        data = read_config_file(path)
        return model.model_validate(topic_aliases(data) if model is Topic else data)
    except ValidationError as error:
        raise ConfigError(f"配置文件 {path} 校验失败：\n{error}") from error
