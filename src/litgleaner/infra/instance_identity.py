"""每个数据目录一份随机身份，浏览器扩展据此在端口变化后认出同一个拾穗（ADR 0026）。"""

import os
import re
import secrets
from pathlib import Path

from litgleaner.domain.errors import ConfigError

IDENTITY_FILE = "instance-id"
_VALID = re.compile(r"[A-Za-z0-9_-]{32,128}")


def _read(path: Path) -> str:
    try:
        value = path.read_text(encoding="utf-8").strip()
    except OSError as error:
        raise ConfigError(f"无法读取数据目录身份 {path}：{error}") from error
    if not _VALID.fullmatch(value):
        raise ConfigError(f"数据目录身份 {path} 内容无效：删除 {IDENTITY_FILE} 后重启会重新生成")
    return value


def load_instance_id(directory: Path) -> str:
    path = directory / IDENTITY_FILE
    if path.exists():
        return _read(path)
    directory.mkdir(parents=True, exist_ok=True)
    value = secrets.token_urlsafe(32)
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return _read(path)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(value)
    return value
