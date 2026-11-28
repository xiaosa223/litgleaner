import sqlite3

import pytest
from alembic import command

from litgleaner.infra.db.migrate import alembic_config, upgrade_database
from litgleaner.infra.db.search_index import register_search_functions

TRIGGERS = (
    "SELECT name,sql FROM sqlite_master WHERE type='trigger' "
    "AND tbl_name='explanation' ORDER BY name"
)


def test_explanation_triggers_survive_batch_and_kind_downgrade(tmp_path):
    path = tmp_path / "wave11.db"
    url = f"sqlite:///{path}"
    command.upgrade(alembic_config(url), "0040")
    with sqlite3.connect(path) as db:
        register_search_functions(db)
        db.execute(
            "INSERT INTO paper(id,title,title_key,authors,first_seen_at) "
            "VALUES('P','Paper','paper','[]','t')"
        )
        db.execute("INSERT INTO explanation VALUES('G','P','guide','f','v','en','t','{}')")
        triggers = db.execute(TRIGGERS).fetchall()
    upgrade_database(url)
    with sqlite3.connect(path) as db:
        assert db.execute(TRIGGERS).fetchall() == triggers
        db.execute("INSERT INTO explanation VALUES('A','P','principle','f','code','en','t','{}')")
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("UPDATE explanation SET reading_language='zh-CN' WHERE id='G'")
        db.execute(
            "INSERT INTO miss_log VALUES('M','topic','10.1000/x','not_discovered','detail','t')"
        )
        with pytest.raises(sqlite3.IntegrityError, match="immutable"):
            db.execute("DELETE FROM miss_log")
    command.downgrade(alembic_config(url), "0040")
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT id FROM explanation").fetchall() == [("G",)]
        assert db.execute(TRIGGERS).fetchall() == triggers
        with pytest.raises(sqlite3.IntegrityError, match="ck_explanation_kind"):
            db.execute(
                "INSERT INTO explanation VALUES('A','P','principle','f','code','en','t','{}')"
            )
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE name IN ('miss_log','public_review')"
        ).fetchall()
    upgrade_database(url)
