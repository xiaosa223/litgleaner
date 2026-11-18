import os
import tempfile
from pathlib import Path

from litgleaner.domain.errors import ConfigError


def atomic_write(path: Path, content: bytes) -> None:
    descriptor, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def read_optional(path: Path, error_code: str) -> bytes | None:
    try:
        return path.read_bytes() if path.exists() else None
    except OSError:
        raise ConfigError(error_code) from None


def write_with_backup(path: Path, content: bytes, previous: bytes | None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if previous is not None:
        atomic_write(path.with_suffix(f"{path.suffix}.bak"), previous)
    atomic_write(path, content)
