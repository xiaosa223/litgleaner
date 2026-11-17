import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from litgleaner.infra.db.database import Database
from litgleaner.infra.db.migrate import alembic_config, upgrade_database

_INSERT = (
    "INSERT INTO concept_occurrence(concept_id,paper_id,role,definition,page,bbox,verified,"
    "input_hash,producer_version,created_at{extra}) VALUES "
    "(:cid,'P','core',NULL,0,NULL,0,'h','v','t'{value})"
)


def _occurrence(db: Database, cid: str, kind: str | None = None, *, with_kind: bool) -> None:
    extra, value = (",kind", ",:kind") if with_kind else ("", "")
    statement = text(_INSERT.format(extra=extra, value=value))
    params = {"cid": cid, "kind": kind} if with_kind else {"cid": cid}
    db.write(statement.bindparams(**params))


@pytest.fixture
def legacy(tmp_path):
    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    command.upgrade(alembic_config(url), "0029")
    db = Database(url)
    db.write(
        text(
            "INSERT INTO paper(id,title,title_key,authors,first_seen_at) "
            "VALUES ('P','P','p','[]','t')"
        )
    )
    for cid in ("C1", "C2", "C3"):
        db.write(
            text("INSERT INTO concept(id,name,created_at) VALUES (:id,:id,'t')").bindparams(id=cid)
        )
    _occurrence(db, "C1", with_kind=False)
    yield url, db
    db.dispose()


def test_upgrade_adds_nullable_checked_kind_and_keeps_old_rows(legacy):
    url, db = legacy
    command.upgrade(alembic_config(url), "0030")
    assert db.fetch(text("SELECT kind FROM concept_occurrence"))[0].kind is None
    _occurrence(db, "C2", "dataset", with_kind=True)
    with pytest.raises(IntegrityError):
        _occurrence(db, "C3", "variable", with_kind=True)
    with pytest.raises(IntegrityError, match="immutable"):
        db.write(text("UPDATE concept_occurrence SET kind='method' WHERE concept_id='C1'"))


def test_downgrade_drops_kind_and_keeps_rows(legacy):
    url, db = legacy
    before = db.fetch(text("SELECT sql FROM sqlite_master WHERE name='concept_occurrence'"))
    upgrade_database(url)
    _occurrence(db, "C2", "metric", with_kind=True)
    command.downgrade(alembic_config(url), "0029")
    after = db.fetch(text("SELECT sql FROM sqlite_master WHERE name='concept_occurrence'"))
    assert after == before
    assert [row.concept_id for row in db.fetch(text("SELECT * FROM concept_occurrence"))] == [
        "C1",
        "C2",
    ]
