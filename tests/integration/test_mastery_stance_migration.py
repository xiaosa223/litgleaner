import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from litgleaner.infra.db.database import Database
from litgleaner.infra.db.migrate import alembic_config, upgrade_database

_EVENT = (
    "INSERT INTO mastery_event(id,concept_id,kind,level,rating,created_at) "
    "VALUES (:id,'C1',:kind,:level,:rating,'2026-11-16T00:00:00+00:00')"
)


def _insert(db: Database, event_id: str, kind: str, level=None, rating=None) -> None:
    db.write(text(_EVENT).bindparams(id=event_id, kind=kind, level=level, rating=rating))


@pytest.fixture
def legacy(tmp_path):
    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    command.upgrade(alembic_config(url), "0027")
    db = Database(url)
    db.write(text("INSERT INTO concept(id,name,created_at) VALUES ('C1','LIME','t')"))
    _insert(db, "E1", "override", level=2)
    yield url, db
    db.dispose()


def _rows(db: Database) -> list:
    return db.fetch(text("SELECT * FROM mastery_event ORDER BY id"))


def _schema(db: Database) -> list:
    return db.fetch(
        text("SELECT type,name,sql FROM sqlite_master WHERE tbl_name='mastery_event' ORDER BY name")
    )


def test_upgrade_accepts_track_and_dismiss_and_keeps_rows_and_triggers(legacy):
    url, db = legacy
    before_rows = _rows(db)
    triggers = [row for row in _schema(db) if row.type != "table"]
    with pytest.raises(IntegrityError):
        _insert(db, "E2", "track")
    upgrade_database(url)
    assert _rows(db) == before_rows
    assert [row for row in _schema(db) if row.type != "table"] == triggers
    _insert(db, "E2", "track")
    _insert(db, "E3", "dismiss")
    with pytest.raises(IntegrityError):
        _insert(db, "E4", "track", level=2)
    with pytest.raises(IntegrityError):
        _insert(db, "E5", "dismiss", rating="remembered")
    with pytest.raises(IntegrityError):
        _insert(db, "E6", "skip")
    with pytest.raises(IntegrityError, match="mastery_event_immutable"):
        db.write(text("DELETE FROM mastery_event WHERE id='E2'"))
    assert db.fetch(text("PRAGMA integrity_check"))[0][0] == "ok"


def test_downgrade_restores_definition_and_refuses_to_lose_stances(legacy):
    url, db = legacy
    original = _schema(db)
    upgrade_database(url)
    command.downgrade(alembic_config(url), "0027")
    assert _schema(db) == original
    upgrade_database(url)
    _insert(db, "E2", "track")
    with pytest.raises(RuntimeError, match="track"):
        command.downgrade(alembic_config(url), "0027")
    assert len(_rows(db)) == 2
