"""文件存储接口。业务代码只使用键，不出现文件路径。"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class BlobEntry:
    key: str
    size: int
    modified_at: datetime


class BlobStore(Protocol):
    def put(self, key: str, content: bytes) -> None: ...

    def get(self, key: str) -> bytes: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...

    def size(self, key: str) -> int:
        """Return the object size or zero if it does not exist."""
        ...

    def entries(self, prefix: str = "") -> Iterator[BlobEntry]: ...

    def close(self) -> None: ...
