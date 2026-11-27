"""SQLite 连接和事务。atomic 内的所有操作共用一个事务，可以嵌套。

当前事务按线程隔离：常驻服务里 HTTP 请求和调度在不同线程，彼此不能借用对方的事务。
"""

import json
import sqlite3
import threading
from collections.abc import Iterable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from sqlalchemy import Connection, Executable, Row, Select, create_engine, event, func, select
from sqlalchemy.engine import Engine, make_url

from litgleaner.infra.db.search_index import register_search_functions


def requested_ids(ids: Iterable[str]) -> Select[tuple[str]]:
    items = func.json_each(json.dumps(tuple(dict.fromkeys(ids)))).table_valued("value")
    return select(items.c.value)


def ensure_parent_dir(url: str) -> None:
    database = make_url(url).database
    if database and database != ":memory:":
        Path(database).parent.mkdir(parents=True, exist_ok=True)


def _set_pragmas(connection: Any, _record: Any) -> None:
    register_search_functions(connection)
    cursor = connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.close()


def open_read_only_connection(path: Path) -> sqlite3.Connection:
    uri = path.as_uri() + "?mode=ro"
    if not any(Path(f"{path}{suffix}").exists() for suffix in ("-wal", "-shm")):
        uri += "&immutable=1"
    connection = sqlite3.connect(uri, uri=True, check_same_thread=False)
    register_search_functions(connection)
    return connection


class Database:
    def __init__(self, url: str, *, read_only: bool = False) -> None:
        self._engine: Engine
        if read_only:
            path = Path(make_url(url).database or "").resolve()
            self._engine = create_engine(url, creator=lambda: open_read_only_connection(path))
        else:
            ensure_parent_dir(url)
            self._engine = create_engine(url)
            event.listen(self._engine, "connect", _set_pragmas)
        self._local = threading.local()

    def dispose(self) -> None:
        self._engine.dispose()

    @property
    def _active(self) -> Connection | None:
        active: Connection | None = getattr(self._local, "connection", None)
        return active

    @contextmanager
    def atomic(self) -> Iterator[None]:
        if getattr(self._local, "readonly", False):
            raise RuntimeError("不能在只读快照 read_snapshot 内开启写事务")
        if self._active is not None:
            yield
            return
        with self._engine.begin() as connection:
            # 先取写锁，再读判重键。SQLite 的延迟事务会让两个请求都读到“不存在”，
            # 随后各建一篇论文；busy_timeout 让后来的短事务等待前一个提交。
            connection.exec_driver_sql("BEGIN IMMEDIATE")
            self._local.connection = connection
            try:
                yield
            finally:
                self._local.connection = None

    @contextmanager
    def read_snapshot(self) -> Iterator[None]:
        if self._active is not None:
            previous = getattr(self._local, "readonly", False)
            self._local.readonly = True
            try:
                yield
            finally:
                self._local.readonly = previous
            return
        with self._engine.begin() as connection:
            connection.exec_driver_sql("BEGIN")
            self._local.connection = connection
            self._local.readonly = True
            try:
                yield
            finally:
                self._local.readonly = False
                self._local.connection = None

    def fetch(self, statement: Executable) -> Sequence[Row[Any]]:
        if (active := self._active) is not None:
            return active.execute(statement).all()
        with self._engine.begin() as connection:
            return connection.execute(statement).all()

    def write(self, statement: Executable) -> int:
        """返回受影响行数。"""
        if getattr(self._local, "readonly", False):
            raise RuntimeError("不能在只读快照 read_snapshot 内执行写入")
        if (active := self._active) is not None:
            return active.execute(statement).rowcount
        with self._engine.begin() as connection:
            return connection.execute(statement).rowcount
