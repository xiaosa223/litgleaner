import stat
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from sqlalchemy.exc import OperationalError

from litgleaner.application.retention import GCReport, collect
from litgleaner.domain.errors import ConfigError, LitGleanerError
from litgleaner.infra.config import LoadedConfig
from litgleaner.infra.db.migrate import head_revision
from litgleaner.infra.db.store import SqlStore
from litgleaner.infra.read_settings import ReadSettings
from litgleaner.infra.run_lock import try_all_run_locks
from litgleaner.ports.retention import StoredArtifact


class GCBusy(LitGleanerError):
    pass


class _LocalRetentionFiles:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _file(self, key: str) -> Path:
        relative = PurePosixPath(key)
        if (
            relative.is_absolute()
            or str(relative) != key
            or ".." in relative.parts
            or "\\" in key
            or ":" in key
        ):
            raise ValueError(f"无效的存储键：{key}")
        path = self._root.joinpath(*relative.parts)
        if path.resolve() != path:
            raise ValueError(f"存储键经过符号链接：{key}")
        return path

    def size(self, key: str) -> int:
        path = self._file(key)
        try:
            info = path.lstat()
        except FileNotFoundError:
            return 0
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"存储键未指向普通文件：{key}")
        return info.st_size

    def delete(self, key: str) -> None:
        self._file(key).unlink(missing_ok=True)

    def raw_artifacts(self) -> tuple[StoredArtifact, ...]:
        records = []
        for namespace in ("raw", "survey_raw"):
            for relative, _size in _files(self._root / namespace):
                key = (Path(namespace) / relative).as_posix()
                try:
                    info = self._file(key).stat()
                except FileNotFoundError:
                    continue
                created = datetime.fromtimestamp(info.st_mtime, UTC).isoformat()
                records.append(StoredArtifact("", "raw", key, created, None, False))
        return tuple(records)


@contextmanager
def open_current_store(
    config: ReadSettings | LoadedConfig, *, read_only: bool
) -> Iterator[SqlStore]:
    if not config.database_path.is_file():
        raise ConfigError(f"数据库不存在：{config.database_path}")
    store = SqlStore(config.database_url, read_only=read_only)
    try:
        try:
            revision = store.storage_schema_revision()
        except OperationalError as error:
            if "no such table: alembic_version" not in str(error.orig):
                raise
            revision = None
        if revision != head_revision():
            raise ConfigError("数据库不是最新版本，请先执行：litgleaner db upgrade")
        yield store
    finally:
        store.dispose()


def _files(root: Path) -> Iterator[tuple[Path, int]]:
    if not root.is_dir():
        return
    for folder, _dirs, names in root.walk():
        for name in names:
            path = folder / name
            try:
                info = path.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISREG(info.st_mode):
                yield path.relative_to(root), info.st_size


def _database_bytes(path: Path) -> int:
    size = 0
    for suffix in ("", "-wal", "-shm"):
        try:
            size += Path(f"{path}{suffix}").stat().st_size
        except FileNotFoundError:
            continue
    return size


def storage_stats(config: ReadSettings | LoadedConfig) -> dict[str, int]:
    with open_current_store(config, read_only=True) as store:
        counts = store.storage_counts()
        counts["database_bytes"] = _database_bytes(config.database_path)
    sizes: Counter[str] = Counter()
    files: Counter[str] = Counter()
    for path, size in _files(config.path(config.app.blob_root)):
        namespace = path.parts[0] if len(path.parts) > 1 else "(root)"
        sizes[namespace] += size
        files[namespace] += 1
    counts.update({f"blob_bytes:{name}": size for name, size in sizes.items()})
    counts.update({f"blob_files:{name}": count for name, count in files.items()})
    counts["blob_bytes"] = sizes.total()
    counts["blob_files"] = files.total()
    archive_files = archive_bytes = 0
    for _, size in _files(config.path(config.app.archive_dir)):
        archive_files += 1
        archive_bytes += size
    counts["archive_files"] = archive_files
    counts["archive_bytes"] = archive_bytes
    return counts


def run_gc(
    config: ReadSettings | LoadedConfig, *, dry_run: bool = True, now: datetime | None = None
) -> GCReport:
    at = now if now is not None else datetime.now(UTC)
    policy = config.retention
    files = _LocalRetentionFiles(config.path(config.app.blob_root))
    if dry_run:
        with open_current_store(config, read_only=True) as store:
            return collect(store.retention, files, policy, now=at)
    if not config.database_path.is_file():
        raise ConfigError(f"数据库不存在：{config.database_path}")
    with try_all_run_locks(config) as acquired:
        if not acquired:
            raise GCBusy("已有流程正在运行，本次退出")
        with open_current_store(config, read_only=False) as store:
            return collect(store.retention, files, policy, now=at, dry_run=False)
