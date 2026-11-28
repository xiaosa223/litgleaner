import threading
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from litgleaner.infra.config_overlay import LocalOverlay

_LOCK = threading.RLock()


@contextmanager
def app_overlay(
    directory: Path, read_error: str, changed_error: str, *, base_dir: Path | None = None
) -> Iterator[LocalOverlay]:
    with _LOCK:
        yield LocalOverlay.for_stem(directory, "app", read_error, changed_error, base_dir=base_dir)
