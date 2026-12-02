import stat
from collections import Counter
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy.exc import OperationalError

from litgleaner.application.retention import GCReport, collect
from litgleaner.domain.errors import ConfigError, LitGleanerError
from litgleaner.infra.config import LoadedConfig
from litgleaner.infra.db.migrate import head_revision
from litgleaner.infra.db.store import SqlStore
from litgleaner.infra.read_settings import ReadSettings
from litgleaner.infra.run_lock import try_all_run_locks
from litgleaner.ports.blobstore import BlobStore
from litgleaner.ports.retention import StoredArtifact


class GCBusy(LitGleanerError):
    pass


class _BlobRetentionFiles:
    def __init__(self, blobs: BlobStore) -> None:
        self._blobs = blobs

    def size(self, key: str) -> int:
        return self._blobs.size(key)

    def delete(self, key: str) -> None:
        self._blobs.delete(key)

    def raw_artifacts(self) -> tuple[StoredArtifact, ...]:
        return tuple(
            StoredArtifact("", "raw", item.key, item.modified_at.isoformat(), None, False)
            for prefix in ("raw/", "survey_raw/")
            for item in self._blobs.entries(prefix)
        )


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


def storage_stats(config: ReadSettings | LoadedConfig, blobs: BlobStore) -> dict[str, int]:
    with open_current_store(config, read_only=True) as store:
        counts = store.storage_counts()
        counts["database_bytes"] = _database_bytes(config.database_path)
    sizes: Counter[str] = Counter()
    files: Counter[str] = Counter()
    for item in blobs.entries():
        prefix, separator, _ = item.key.partition("/")
        namespace = prefix if separator else "(root)"
        sizes[namespace] += item.size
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
    config: ReadSettings | LoadedConfig,
    blobs: BlobStore,
    *,
    dry_run: bool = True,
    now: datetime | None = None,
) -> GCReport:
    at = now if now is not None else datetime.now(UTC)
    policy = config.retention
    files = _BlobRetentionFiles(blobs)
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
