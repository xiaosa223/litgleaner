import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import event, inspect
from sqlalchemy.engine import Engine
from tests.integration.test_source_capture_repo import attempt

from litgleaner.infra.db.migrate import alembic_config, current_revision, head_revision
from litgleaner.infra.db.schema import metadata
from litgleaner.infra.db.schema_rules import include_schema_object
from litgleaner.infra.db.store import SqlStore


def test_replay_migration_keeps_capture_and_roundtrips_receipts(tmp_path):
    url = f"sqlite:///{tmp_path / 'replay-migration.db'}"
    config = alembic_config(url)
    command.upgrade(config, "0038")
    store = SqlStore(url)
    try:
        captured = attempt()
        store.source_captures.start(captured)
        command.upgrade(config, "head")
        assert current_revision(url) == head_revision() == "0041"
        with store._db._engine.connect() as connection:
            context = MigrationContext.configure(
                connection, opts={"include_object": include_schema_object}
            )
            assert compare_metadata(context, metadata) == []
        store.source_captures.complete_replay(captured.id, "decoder-v1", captured.started_at)
        assert store.source_captures.replay_completed(captured.id, "decoder-v1")
        assert not store.source_captures.replay_completed(captured.id, "decoder-v2")
        command.downgrade(config, "0038")
        assert "source_replay_completion" not in inspect(store._db._engine).get_table_names()
        assert store.source_captures.get(captured.id) == captured
        command.upgrade(config, "head")
        assert not store.source_captures.replay_completed(captured.id, "decoder-v1")
        assert store.source_captures.get(captured.id) == captured
    finally:
        store.dispose()


def test_replay_schema_version_and_table_rollback_together(tmp_path):
    url = f"sqlite:///{tmp_path / 'replay-failure.db'}"
    config = alembic_config(url)
    command.upgrade(config, "0038")
    store = SqlStore(url)

    def fail(_connection, _cursor, statement, _parameters, _context, _many):
        if statement.strip().startswith("UPDATE alembic_version"):
            raise RuntimeError("injected replay version failure")

    event.listen(Engine, "before_cursor_execute", fail)
    try:
        with pytest.raises(RuntimeError, match="injected replay version failure"):
            command.upgrade(config, "0039")
    finally:
        event.remove(Engine, "before_cursor_execute", fail)
    assert current_revision(url) == "0038"
    assert "source_replay_completion" not in inspect(store._db._engine).get_table_names()
    store.dispose()
