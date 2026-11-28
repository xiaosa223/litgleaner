import sqlite3

import pytest
from alembic import command

from litgleaner.infra.db.migrate import alembic_config
from litgleaner.infra.db.search_index import register_search_functions


def test_0040_upgrade_constraints_and_downgrade_preserve_prior_rows(tmp_path):
    path = tmp_path / "wave8.db"
    config = alembic_config(f"sqlite:///{path}")
    command.upgrade(config, "0039")
    with sqlite3.connect(path) as db:
        register_search_functions(db, None)
        db.executemany(
            "INSERT INTO paper(id,title,title_key,authors,first_seen_at) VALUES (?,?,?,'[]','t')",
            [("source", "Source", "source"), ("target", "Target", "target")],
        )
        db.execute("INSERT INTO concept VALUES ('concept','Prior concept','t')")
    command.upgrade(config, "0040")
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("INSERT INTO concept_note VALUES ('note','concept','first',1,'t')")
        db.execute("INSERT INTO concept_note VALUES ('clear','concept','',2,'later')")
        with pytest.raises(sqlite3.IntegrityError, match="UNIQUE"):
            db.execute("INSERT INTO concept_note VALUES ('duplicate','concept','second',1,'t')")
        with pytest.raises(sqlite3.IntegrityError, match="FOREIGN KEY"):
            db.execute("INSERT INTO concept_note VALUES ('orphan','missing','text',1,'t')")
        insert = (
            "INSERT INTO paper_mention VALUES ('mention',?,'doc','source',NULL,?,'word','text','t')"
        )
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            db.execute(insert, ("unknown", "target"))
        with pytest.raises(sqlite3.IntegrityError, match="CHECK"):
            db.execute(insert, ("paper_body", "source"))
        db.execute(insert, ("paper_body", "target"))
    command.downgrade(config, "0039")
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT id FROM paper ORDER BY id").fetchall() == [
            ("source",),
            ("target",),
        ]
        assert db.execute("SELECT name FROM concept").fetchone() == ("Prior concept",)
        assert not db.execute(
            "SELECT name FROM sqlite_master WHERE name IN ('concept_note', 'paper_mention')"
        ).fetchall()
