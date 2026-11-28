import json
import os
import shutil
import sqlite3
import stat
import sys
import tempfile
import threading
from pathlib import Path

from litgleaner.domain.errors import InvalidRequest
from litgleaner.infra.atomic_file import atomic_write
from litgleaner.infra.config import LoadedConfig
from litgleaner.infra.config_overlay import LocalOverlay
from litgleaner.infra.db.backup import _vacuum_into
from litgleaner.ports.app_settings import DataDirView


def app_data_root() -> Path:
    if override := os.environ.get("LITGLEANER_APP_DATA_DIR"):
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library/Application Support"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", str(Path.home() / "AppData/Roaming")))
    return Path(os.environ.get("XDG_DATA_HOME", str(Path.home() / ".local/share")))


def pointer_path() -> Path:
    return app_data_root() / "litgleaner/data-dir.json"


def _normalized_path(value: str) -> Path:
    if not value.strip() or "\0" in value:
        raise InvalidRequest("数据目录不能为空或包含无效字符")
    path = Path(value).expanduser()
    if not path.is_absolute() or ".." in path.parts:
        raise InvalidRequest("数据目录必须是规范化的绝对路径")
    for component in (*reversed(path.parents), path):
        try:
            mode = component.lstat().st_mode
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(mode) or component.is_junction():
            raise InvalidRequest("数据目录及其父目录不能是符号链接")
    return path.resolve()


def resolve_configured_data_dir() -> Path | None:
    pointer = pointer_path()
    if not pointer.exists():
        return None
    try:
        data = json.loads(pointer.read_text(encoding="utf-8"))
        value = data.get("data_dir") if isinstance(data, dict) else None
        if not isinstance(value, str):
            raise ValueError("missing data_dir")
        return _normalized_path(value)
    except (OSError, ValueError) as error:
        raise InvalidRequest("无法读取数据目录设置") from error


def _copy_file(source: Path, target: Path) -> None:
    _normalized_path(str(target))
    if source.is_symlink() or target.is_symlink():
        raise InvalidRequest("迁移数据中不能包含符号链接")
    if target.exists():
        if not target.is_file() or source.read_bytes() != target.read_bytes():
            raise InvalidRequest(f"目标目录已有不同文件，未覆盖：{target.name}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as reader, target.open("xb") as writer:
        shutil.copyfileobj(reader, writer)
    shutil.copystat(source, target)


def _copy_tree(source: Path, target: Path, *, config: bool = False) -> None:
    if source.is_symlink():
        raise InvalidRequest("迁移数据中不能包含符号链接")
    if not source.is_dir():
        return
    for item in source.rglob("*"):
        if item.is_symlink():
            raise InvalidRequest("迁移数据中不能包含符号链接")
        if item.is_file() and (not config or item.suffix.lower() in {".yaml", ".yml", ".json"}):
            _copy_file(item, target / item.relative_to(source))


class DataDirSettings:
    def __init__(self, config: LoadedConfig) -> None:
        self.config = config
        self.current = config.database_path.parent.resolve()
        self.default = (app_data_root() / "litgleaner").resolve()
        self._lock = threading.Lock()

    def view(self) -> DataDirView:
        configured = resolve_configured_data_dir()
        return DataDirView(
            str(self.current),
            str(configured) if configured else None,
            str(self.default),
            configured is not None and configured != self.current,
        )

    def save(self, value: str, *, copy_existing: bool) -> DataDirView:
        with self._lock:
            try:
                target = self._target(value, copy_existing=copy_existing)
                _normalized_path(str(target / "config"))
                _normalized_path(str(target / "blobs"))
                (target / "config").mkdir(parents=True, exist_ok=True)
                if copy_existing:
                    self._copy(target)
                pointer = pointer_path()
                pointer.parent.mkdir(parents=True, exist_ok=True)
                atomic_write(pointer, json.dumps({"data_dir": str(target)}).encode("utf-8"))
                return DataDirView(str(self.current), str(target), str(self.default), True)
            except (OSError, ValueError, sqlite3.Error) as error:
                raise InvalidRequest("数据目录不可写或迁移失败，请检查权限和目标空间") from error

    def _target(self, value: str, *, copy_existing: bool) -> Path:
        target = _normalized_path(value)
        bundle = self.config.bundle_dir
        if bundle is not None and target.is_relative_to(bundle.resolve()):
            raise InvalidRequest("数据目录不能位于安装包内")
        if target == self.current:
            raise InvalidRequest("请选择不同于当前数据目录的位置")
        sources = (
            self.current,
            self.config.settings_dir.resolve(),
            self.config.path(self.config.app.blob_root).resolve(),
        )
        if copy_existing and any(
            target.is_relative_to(source) or source.is_relative_to(target) for source in sources
        ):
            raise InvalidRequest("迁移目标与当前目录不能互相包含")
        target.mkdir(parents=True, exist_ok=True)
        descriptor, probe = tempfile.mkstemp(prefix=".litgleaner-write-", dir=target)
        os.close(descriptor)
        Path(probe).unlink()
        return target

    def _copy(self, target: Path) -> None:
        config = self.config
        database = target / config.database_path.name
        if database.exists() or database.is_symlink():
            raise InvalidRequest("目标目录已有数据库，未覆盖")
        _copy_tree(config.settings_dir, target / "config", config=True)
        _copy_tree(config.path(config.app.blob_root), target / "blobs")
        overlay = LocalOverlay.for_stem(
            target / "config", "app", "无法读取迁移配置", "迁移配置已变化", base_dir=config.base_dir
        )
        full = overlay.load()
        full.update(database=database.name, blob_root="blobs", prompts_dir=str(config.prompts_path))
        overlay.write(full)
        if config.database_path.is_file():
            _vacuum_into(config.database_path, database)
