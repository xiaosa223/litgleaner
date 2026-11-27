import sqlite3
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine

from litgleaner.application.preferences import put
from litgleaner.domain.errors import InvalidRequest
from litgleaner.infra.db.migrate import alembic_config, upgrade_database
from litgleaner.infra.db.schema import metadata
from litgleaner.infra.db.schema_rules import include_schema_object
from litgleaner.infra.db.store import SqlStore


@pytest.mark.parametrize("existing", [False, True])
def test_migration_fresh_and_existing(tmp_path, existing):
    path = tmp_path / "prefs.db"
    url = f"sqlite:///{path}"
    if existing:
        command.upgrade(alembic_config(url), "0035")
        with sqlite3.connect(path) as connection:
            connection.execute(
                "INSERT INTO venue_snapshot(issn_l,issns,source,fetched_at) "
                "VALUES ('0028-0836','[]','Directory','time')"
            )
    upgrade_database(url)
    with sqlite3.connect(path) as connection:
        connection.execute("INSERT INTO ui_preference VALUES ('key','null','time')")
        with pytest.raises(sqlite3.IntegrityError):
            connection.execute("INSERT INTO ui_preference VALUES ('bad','invalid','time')")
        if existing:
            assert connection.execute("SELECT issn_l FROM venue_snapshot").fetchall() == [
                ("0028-0836",)
            ]
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(
                connection, opts={"include_object": include_schema_object}
            )
            assert compare_metadata(context, metadata) == []
    finally:
        engine.dispose()


@pytest.fixture
def store(tmp_path):
    url = f"sqlite:///{tmp_path / 'prefs.db'}"
    upgrade_database(url)
    result = SqlStore(url)
    yield result
    result.dispose()


def test_repository_round_trip_and_reopen(store, tmp_path):
    values = {
        "theme": "中文",
        "size": 1.5,
        "toggle": False,
        "empty": None,
        "nested": {"items": [1, True, None]},
    }
    assert store.preferences.all() == {}
    for key, value in values.items():
        store.preferences.put(key, value, "first")
    assert store.preferences.all() == values
    store.preferences.put("theme", ["dark"], "second")
    store.preferences.delete("empty")
    store.preferences.delete("empty")
    other = SqlStore(f"sqlite:///{tmp_path / 'prefs.db'}")
    try:
        assert other.preferences.all() == {
            key: (["dark"] if key == "theme" else value)
            for key, value in values.items()
            if key != "empty"
        }
    finally:
        other.dispose()
    with sqlite3.connect(tmp_path / "prefs.db") as connection:
        assert connection.execute(
            "SELECT updated_at FROM ui_preference WHERE key='theme'"
        ).fetchone() == ("second",)


def test_concurrent_new_keys_cannot_exceed_capacity(store):
    with store.atomic():
        for index in range(499):
            store.preferences.put(f"key{index}", None, "time")
    barrier = Barrier(2)

    def insert(key):
        barrier.wait(timeout=5)
        try:
            put(store, key, None, "now")
            return True
        except InvalidRequest:
            return False

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(insert, ("new1", "new2")))
    assert sorted(results) == [False, True]
    assert len(store.preferences.all()) == 500
    put(store, "key0", True, "later")
    assert store.preferences.all()["key0"] is True
