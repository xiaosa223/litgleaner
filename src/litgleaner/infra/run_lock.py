import errno
import os
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO

from litgleaner.infra.config import LoadedConfig
from litgleaner.infra.read_settings import ReadSettings

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl


def _try_lock(handle: BinaryIO) -> bool:
    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write(b"\0")
        handle.flush()
    handle.seek(0)
    try:
        if sys.platform == "win32":
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        if error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            return False
        raise
    return True


@contextmanager
def _try_lock_path(path: Path) -> Iterator[bool]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        yield _try_lock(handle)


@contextmanager
def try_run_lock(config: ReadSettings | LoadedConfig) -> Iterator[bool]:
    path = config.path(config.app.database).with_suffix(".lock")
    with _try_lock_path(path) as acquired:
        yield acquired


@contextmanager
def try_subscription_lock(directory: Path) -> Iterator[bool]:
    with _try_lock_path(directory / "subscription-session.lock") as acquired:
        yield acquired


@contextmanager
def try_interactive_lock(config: ReadSettings | LoadedConfig) -> Iterator[bool]:
    path = config.path(config.app.database).with_suffix(".interactive.lock")
    with _try_lock_path(path) as acquired:
        yield acquired


@contextmanager
def try_institutional_pdf_lock(config: ReadSettings | LoadedConfig) -> Iterator[bool]:
    path = config.path(config.app.database).with_suffix(".institutional-pdf.lock")
    with _try_lock_path(path) as acquired:
        yield acquired


@contextmanager
def try_all_run_locks(config: ReadSettings | LoadedConfig) -> Iterator[bool]:
    with try_run_lock(config) as main_ok:
        if not main_ok:
            yield False
            return
        with try_interactive_lock(config) as interactive_ok:
            if not interactive_ok:
                yield False
                return
            with try_institutional_pdf_lock(config) as institutional_ok:
                yield institutional_ok
