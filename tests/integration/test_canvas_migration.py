import sqlite3

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine
from tests.integration.relation_migration_helpers import (
    AUDIT_TRIGGERS,
    CANVAS_TABLES,
    CANVAS_TRIGGERS,
    MEMORY_TRIGGERS,
)

from litgleaner.infra.db.migrate import (
    alembic_config,
    current_revision,
    head_revision,
    upgrade_database,
)
from litgleaner.infra.db.schema import metadata
from litgleaner.infra.db.schema_rules import include_schema_object
from litgleaner.infra.db.search_index import register_search_functions


def _snapshot(path):
    with sqlite3.connect(path) as connection:
        return connection.execute(
            "SELECT type, name, sql FROM sqlite_master ORDER BY type, name"
        ).fetchall()


def test_0035_upgrade_and_downgrade_preserve_0034_schema_and_facts(tmp_path):
    path = tmp_path / "migration.db"
    url = f"sqlite:///{path}"
    config = alembic_config(url)
    command.upgrade(config, "0034")
    with sqlite3.connect(path) as conn:
        conn.execute(
            "INSERT INTO venue_snapshot(issn_l,issns,source,fetched_at) "
            "VALUES ('0028-0836','[]','Directory','time')"
        )
    before = _snapshot(path)
    upgrade_database(url)
    assert current_revision(url) == head_revision()
    _assert_head_schema(url)
    assert {n for t, n, _ in _snapshot(path) if t == "trigger"} - {
        n for t, n, _ in before if t == "trigger"
    } == CANVAS_TRIGGERS | MEMORY_TRIGGERS | AUDIT_TRIGGERS
    with sqlite3.connect(path) as conn:
        register_search_functions(conn)
        assert {n for t, n, _ in _snapshot(path) if t == "table"} >= CANVAS_TABLES
        conn.execute("INSERT INTO canvas VALUES ('c','topic','What?','[]','t','t',NULL)")
        conn.execute(
            "INSERT INTO canvas_node(id,canvas_id,kind,x,y,created_at,updated_at,text,tag) "
            "VALUES ('n','c','note',0,0,'t','t','','idea')"
        )
        conn.execute("INSERT INTO canvas_note_revision VALUES ('r','n','text','idea','t')")
        for sql in (
            "UPDATE canvas_note_revision SET text = ''",
            "DELETE FROM canvas_note_revision",
            "INSERT OR REPLACE INTO canvas_note_revision VALUES ('r','n','','gap','t')",
        ):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                conn.execute(sql)
    command.downgrade(config, "0034")
    assert _snapshot(path) == before
    with sqlite3.connect(path) as conn:
        assert conn.execute("SELECT issn_l FROM venue_snapshot").fetchall() == [("0028-0836",)]
    upgrade_database(url)
    _assert_head_schema(url)


def _assert_head_schema(url):
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            context = MigrationContext.configure(
                connection, opts={"include_object": include_schema_object}
            )
            assert compare_metadata(context, metadata) == []
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").fetchall() == []
    finally:
        engine.dispose()
