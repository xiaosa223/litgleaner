"""本地文件存储。写入先落临时文件再替换，中途崩溃不会留下半个文件。"""

import os
import stat
import tempfile
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath

from litgleaner.ports.blobstore import BlobEntry


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self._root = root.resolve()

    def _path(self, key: str) -> Path:
        relative = PurePosixPath(key)
        if (
            not relative.parts
            or relative.is_absolute()
            or str(relative) != key
            or ".." in relative.parts
            or "\\" in key
            or ":" in key
        ):
            raise ValueError(f"非法的存储键：{key}")
        path = self._root.joinpath(*relative.parts)
        if path.resolve() != path:
            raise ValueError(f"存储键经过符号链接：{key}")
        return path

    def put(self, key: str, content: bytes) -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
        try:
            with os.fdopen(descriptor, "wb") as handle:
                handle.write(content)
            os.replace(temporary, path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise

    def get(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def size(self, key: str) -> int:
        path = self._path(key)
        try:
            info = path.lstat()
        except FileNotFoundError:
            return 0
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"存储键未指向普通文件：{key}")
        return info.st_size

    def entries(self, prefix: str = "") -> Iterator[BlobEntry]:
        if prefix:
            self._path(prefix.removesuffix("/"))
        parent, separator, _ = prefix.rpartition("/")
        root = self._path(parent) if separator and parent else self._root
        for folder, _, names in root.walk():
            for name in names:
                path = folder / name
                key = path.relative_to(self._root).as_posix()
                if not key.startswith(prefix):
                    continue
                try:
                    info = path.lstat()
                except FileNotFoundError:
                    continue
                if stat.S_ISREG(info.st_mode):
                    yield BlobEntry(
                        key,
                        info.st_size,
                        datetime.fromtimestamp(info.st_mtime, UTC),
                    )

    def close(self) -> None:
        pass
