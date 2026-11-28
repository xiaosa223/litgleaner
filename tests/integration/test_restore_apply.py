import sqlite3
from datetime import UTC, datetime

import pytest
from alembic import command

from litgleaner.domain.errors import LitGleanerError
from litgleaner.infra.db import backup
from litgleaner.infra.db.backup import apply_snapshot, check_snapshot, create_snapshot
from litgleaner.infra.db.migrate import alembic_config, head_revision, upgrade_database

NOW = datetime(2026, 11, 28, tzinfo=UTC)


def test_apply_safety_snapshot_and_wal_cleanup(tmp_path):
    database = tmp_path / "current.db"
    upgrade_database(f"sqlite:///{database}")
    snapshot = create_snapshot(database, tmp_path / "input", keep=2, now=NOW).path
    with sqlite3.connect(database) as connection:
        connection.execute("INSERT INTO source_cursor VALUES ('new', 'q', NULL, '2026-11-28')")
    connection.close()
    for suffix in ("-wal", "-shm"):
        (tmp_path / f"current.db{suffix}").touch()
    report = apply_snapshot(snapshot, database, tmp_path / "backups", keep=2, now=NOW)
    assert report.ok
    with sqlite3.connect(database) as connection:
        assert connection.execute("SELECT count(*) FROM source_cursor").fetchone()[0] == 0
    connection.close()
    safety = list((tmp_path / "backups").glob("*-pre-restore.db"))
    assert len(safety) == 1
    assert check_snapshot(safety[0]).row_counts["source_cursor"] == 1
    assert not list(tmp_path.glob("current.db-*"))
    assert not list(tmp_path.glob(".restore-*"))


def test_old_snapshot_is_upgraded_without_modifying_source(tmp_path):
    snapshot = tmp_path / "old.db"
    command.upgrade(alembic_config(f"sqlite:///{snapshot}"), "0002")
    original = snapshot.read_bytes()
    target = tmp_path / "new/current.db"
    report = apply_snapshot(snapshot, target, tmp_path / "backups", keep=1, now=NOW)
    assert report.ok and report.needs_upgrade
    with sqlite3.connect(target) as connection:
        assert (
            connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]
            == head_revision()
        )
    connection.close()
    assert snapshot.read_bytes() == original


def test_bad_snapshot_does_not_touch_database(tmp_path):
    snapshot, database = tmp_path / "bad.db", tmp_path / "current.db"
    snapshot.write_bytes(b"broken")
    database.write_bytes(b"preserve")
    with pytest.raises(LitGleanerError, match="恢复检查失败"):
        apply_snapshot(snapshot, database, tmp_path / "backups", keep=1, now=NOW)
    assert database.read_bytes() == b"preserve"
    assert not list(tmp_path.glob(".restore-*"))


def test_safety_backup_failure_prevents_replace(tmp_path, monkeypatch):
    database = tmp_path / "current.db"
    upgrade_database(f"sqlite:///{database}")
    snapshot = create_snapshot(database, tmp_path / "input", keep=1, now=NOW).path
    original = database.read_bytes()

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(backup, "_create_snapshot", fail)
    with pytest.raises(LitGleanerError, match="disk full"):
        apply_snapshot(snapshot, database, tmp_path / "backups", keep=1, now=NOW)
    assert database.read_bytes() == original
    assert not list(tmp_path.glob(".restore-*"))


def test_staging_upgrade_failure_preserves_current_database(tmp_path, monkeypatch):
    snapshot, database = tmp_path / "old.db", tmp_path / "current.db"
    command.upgrade(alembic_config(f"sqlite:///{snapshot}"), "0002")
    upgrade_database(f"sqlite:///{database}")
    original = database.read_bytes()
    upgrade = backup.upgrade_database
    calls = []

    def fail_second(url):
        calls.append(url)
        if len(calls) == 2:
            raise RuntimeError("staging migration failed")
        upgrade(url)

    monkeypatch.setattr(backup, "upgrade_database", fail_second)
    with pytest.raises(LitGleanerError, match="恢复升级失败"):
        apply_snapshot(snapshot, database, tmp_path / "backups", keep=1, now=NOW)
    assert len(calls) == 2
    assert database.read_bytes() == original
    assert not list(tmp_path.glob(".restore-*"))
    assert not list((tmp_path / "backups").glob("*.db"))


def test_apply_holds_one_backup_lock_for_rehearsal_stage_and_safety(tmp_path, monkeypatch):
    database = tmp_path / "current.db"
    upgrade_database(f"sqlite:///{database}")
    snapshot = create_snapshot(database, tmp_path / "input", keep=1, now=NOW).path
    actions = []
    original = backup._lock_file

    def lock(handle, *, acquire):
        actions.append(acquire)
        original(handle, acquire=acquire)

    monkeypatch.setattr(backup, "_lock_file", lock)
    assert apply_snapshot(snapshot, database, tmp_path / "backups", keep=1, now=NOW).ok
    assert actions == [True, False]
