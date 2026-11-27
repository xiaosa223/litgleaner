import sqlite3
from importlib import import_module

import pytest
from alembic import command
from alembic.operations import Operations
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, event

from litgleaner.infra.db.database import Database
from litgleaner.infra.db.migrate import alembic_config, current_revision
from litgleaner.infra.db.search_index import register_search_functions
from litgleaner.infra.db.search_repo import SqlSearchRepo


@pytest.fixture
def legacy(tmp_path):
    path = tmp_path / "memory.db"
    config = alembic_config(f"sqlite:///{path}")
    command.upgrade(config, "0036")
    with sqlite3.connect(path) as connection:
        register_search_functions(connection, None)
        connection.execute("INSERT INTO canvas VALUES ('c','topic','ＦＯＣＵＳ','[]','t','t',NULL)")
        connection.execute(
            "INSERT INTO canvas_node(id,canvas_id,kind,x,y,created_at,updated_at,text,tag) "
            "VALUES ('n','c','note',0,0,'t','t','ＮＯＴＥ','idea')"
        )
        connection.execute(
            "INSERT INTO paper(id,title,title_key,authors,first_seen_at) "
            "VALUES ('P','Paper','paper','[]','t')"
        )
        connection.execute(
            "INSERT INTO explanation(id,paper_id,kind,fingerprint,producer_version,"
            "reading_language,created_at,data) VALUES ('G','P','guide','f','v','zh','t','{}')"
        )
        connection.execute(
            "INSERT INTO answer_card(id,paper_id,explanation_id,question_index,revision,"
            "text,created_at) VALUES ('A','P','G',0,1,'ＲＥＣＡＬＬ','t')"
        )
        connection.execute("INSERT INTO qa_thread VALUES ('T','paper','P','Title','t','t')")
        connection.execute(
            "INSERT INTO qa_message(id,paper_id,thread_id,role,request_id,text,data,created_at) "
            "VALUES ('Q','P','T','question','request','Question','{}','t')"
        )
    return path, config


def _schema(path):
    with sqlite3.connect(path) as connection:
        return connection.execute(
            "SELECT type,name,sql FROM sqlite_master "
            "WHERE name NOT LIKE 'sqlite_%' ORDER BY type,name"
        ).fetchall()


def test_upgrade_downgrade_preserves_dependent_trigger_and_0036_schema(legacy):
    path, config = legacy
    before = _schema(path)
    command.upgrade(config, "0037")
    with sqlite3.connect(path) as connection:
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
        assert connection.execute("SELECT thread_id FROM qa_message").fetchall() == [("T",)]
        row = connection.execute(
            "SELECT title,text,search_title,search_text FROM memory_fts WHERE kind='canvas'"
        ).fetchone()
        assert row == ("ＦＯＣＵＳ", "ＮＯＴＥ", "focus", "note")
    command.downgrade(config, "0036")
    assert _schema(path) == before
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT * FROM qa_thread").fetchall() == [
            ("T", "paper", "P", "Title", "t", "t")
        ]
        assert connection.execute("PRAGMA foreign_key_check").fetchall() == []


def test_canvas_note_updates_move_and_blank_content_remove_old_projection(legacy):
    path, config = legacy
    command.upgrade(config, "0037")
    with sqlite3.connect(path) as connection:
        register_search_functions(connection)
        connection.execute("INSERT INTO canvas VALUES ('c2','topic','Other','[]','t','t',NULL)")
        connection.execute(
            "UPDATE canvas_node SET canvas_id='c2',text='ＣＨＡＮＧＥＤ',change_mind='ＷＨＹ' "
            "WHERE id='n'"
        )
        assert connection.execute(
            "SELECT source_version,search_text FROM memory_fts WHERE kind='canvas'"
        ).fetchall() == [("c2", "changed why")]
        connection.execute("UPDATE canvas_node SET text=' ' WHERE id='n'")
        assert connection.execute("SELECT id FROM memory_fts WHERE kind='canvas'").fetchall() == []
        connection.execute("UPDATE canvas_node SET text='Restored' WHERE id='n'")
        connection.execute("DELETE FROM canvas WHERE id='c2'")
        assert connection.execute("SELECT id FROM memory_fts WHERE kind='canvas'").fetchall() == []


def test_answer_card_backfill_insert_and_search_keep_user_authorship(legacy):
    path, config = legacy
    command.upgrade(config, "0037")
    database = Database(f"sqlite:///{path}")
    try:
        search = SqlSearchRepo(database)
        (hit,) = search.find("recall", 20)
        assert (hit.kind, hit.text, hit.title, hit.authorship, hit.canvas_id) == (
            "answer_card",
            "ＲＥＣＡＬＬ",
            "Paper",
            "user",
            None,
        )
        with sqlite3.connect(path) as connection:
            register_search_functions(connection)
            connection.execute(
                "INSERT INTO answer_card(id,paper_id,explanation_id,question_index,revision,"
                "text,created_at) VALUES ('B','P','G',0,2,'ｌａｔｅｒ','t')"
            )
        assert search.find("later", 20)[0].id == "B"
        (candidate,) = search.snapshot("focus").candidates
        assert candidate.canvas_id == "c" and candidate.title == "ＦＯＣＵＳ"
    finally:
        database.dispose()


def test_canvas_backfill_indexes_only_active_notes_and_nonempty_edge_reasons(legacy):
    path, config = legacy
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO canvas_node(id,canvas_id,kind,x,y,created_at,updated_at,text,tag) "
            "VALUES ('blank','c','note',0,0,'t','t',' ','idea')"
        )
        connection.execute(
            "INSERT INTO canvas_node(id,canvas_id,kind,x,y,w,h,name,created_at,updated_at) "
            "VALUES ('frame','c','frame',0,0,40,40,'Not searchable','t','t')"
        )
        connection.execute(
            "INSERT INTO canvas_edge(id,canvas_id,source_id,target_id,type,reason,"
            "created_at,updated_at) "
            "VALUES ('e','c','n','blank','support','ＥＶＩＤＥＮＣＥ','t','t')"
        )
        connection.execute("INSERT INTO canvas VALUES ('hidden','topic','Hidden','[]','t','t','t')")
        connection.execute(
            "INSERT INTO canvas_node(id,canvas_id,kind,x,y,created_at,updated_at,text,tag) "
            "VALUES ('hidden','hidden','note',0,0,'t','t','Hidden note','idea')"
        )
    command.upgrade(config, "0037")
    with sqlite3.connect(path) as connection:
        register_search_functions(connection)
        assert connection.execute(
            "SELECT id,search_text FROM memory_fts WHERE kind='canvas' ORDER BY id"
        ).fetchall() == [("edge:e", "evidence"), ("node:n", "note")]
        connection.execute("UPDATE canvas_edge SET reason=' '")
        assert (
            connection.execute(
                "SELECT id FROM memory_fts WHERE kind='canvas' AND id='edge:e'"
            ).fetchall()
            == []
        )


@pytest.mark.parametrize("table,key", [("canvas_node", "n"), ("canvas_edge", "e")])
def test_canvas_projection_tracks_rename_soft_delete_restore_and_delete(legacy, table, key):
    path, config = legacy
    command.upgrade(config, "0037")
    with sqlite3.connect(path) as connection:
        register_search_functions(connection)
        connection.execute(
            "INSERT INTO canvas_node(id,canvas_id,kind,x,y,created_at,updated_at,text,tag) "
            "VALUES ('n2','c','note',0,0,'t','t','','idea')"
        )
        connection.execute(
            "INSERT INTO canvas_edge(id,canvas_id,source_id,target_id,type,reason,"
            "created_at,updated_at) VALUES ('e','c','n','n2','support','ＲＥＡＳＯＮ','t','t')"
        )
        identity = ("node:" if table == "canvas_node" else "edge:") + key

        def rows():
            return connection.execute(
                "SELECT title,search_text FROM memory_fts WHERE kind='canvas' AND id=?",
                (identity,),
            ).fetchall()

        assert len(rows()) == 1
        connection.execute("UPDATE canvas SET question='ＲＥＮＡＭＥＤ'")
        assert rows()[0][0] == "ＲＥＮＡＭＥＤ"
        connection.execute("UPDATE canvas SET deleted_at='t'")
        assert rows() == []
        connection.execute(f"UPDATE {table} SET deleted_at='t' WHERE id=?", (key,))
        connection.execute("UPDATE canvas SET deleted_at=NULL")
        assert rows() == []
        connection.execute(f"UPDATE {table} SET deleted_at=NULL WHERE id=?", (key,))
        assert len(rows()) == 1
        connection.execute(f"DELETE FROM {table} WHERE id=?", (key,))
        assert rows() == []


def test_canvas_scope_refuses_downgrade_without_partial_changes(legacy):
    path, config = legacy
    command.upgrade(config, "0037")
    with sqlite3.connect(path) as connection:
        connection.execute(
            "INSERT INTO qa_thread(id,scope,canvas_id,title,created_at,updated_at) "
            "VALUES ('thread','canvas','c','','t','t')"
        )
    before = _schema(path)
    with pytest.raises(ValueError, match="canvas QA"):
        command.downgrade(config, "0036")
    assert current_revision(config.attributes["database_url"]) == "0037"
    assert _schema(path) == before


@pytest.mark.parametrize("direction", ["upgrade", "downgrade"])
def test_failed_migration_rolls_back_ddl_fts_and_triggers(legacy, monkeypatch, direction):
    path, config = legacy
    if direction == "downgrade":
        command.upgrade(config, "0037")
    before = _schema(path)
    migration = import_module("litgleaner.infra.db.migrations.versions.0037_user_memory_fts")
    target = "_canvas_triggers" if direction == "upgrade" else "_restore_threads"
    original = getattr(migration, target)

    def fail():
        original()
        raise RuntimeError("injected failure")

    monkeypatch.setattr(migration, target, fail)
    engine = create_engine(f"sqlite:///{path}")
    event.listen(engine, "connect", register_search_functions)
    try:
        with engine.connect() as connection:
            facts = connection.exec_driver_sql("SELECT * FROM memory_fts ORDER BY rowid").all()
            with (
                Operations.context(MigrationContext.configure(connection)),
                pytest.raises(RuntimeError, match="injected failure"),
            ):
                getattr(migration, direction)()
            restored = connection.exec_driver_sql("SELECT * FROM memory_fts ORDER BY rowid").all()
            assert restored == facts
            assert connection.exec_driver_sql("PRAGMA foreign_key_check").all() == []
        assert _schema(path) == before
    finally:
        engine.dispose()


@pytest.mark.parametrize("scope", ["paper", "library", "canvas", "invalid"])
@pytest.mark.parametrize("paper_id", [None, "P"])
@pytest.mark.parametrize("canvas_id", [None, "c"])
def test_scope_constraint_exactly_matches_metadata(legacy, scope, paper_id, canvas_id):
    path, config = legacy
    command.upgrade(config, "0037")
    valid = (scope, paper_id, canvas_id) in {
        ("paper", "P", None),
        ("library", None, None),
        ("canvas", None, "c"),
    }
    with sqlite3.connect(path) as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        sql = (
            "INSERT INTO qa_thread(id,scope,paper_id,canvas_id,title,created_at,updated_at) "
            "VALUES ('thread',?,?,?,'','t','t')"
        )
        if valid:
            connection.execute(sql, (scope, paper_id, canvas_id))
        else:
            with pytest.raises(sqlite3.IntegrityError, match="ck_qa_thread_scope"):
                connection.execute(sql, (scope, paper_id, canvas_id))
        definition = connection.execute(
            "SELECT sql FROM sqlite_master WHERE name='qa_thread'"
        ).fetchone()[0]
        assert "fk_qa_thread_canvas" in definition
        assert connection.execute("PRAGMA table_info(qa_thread)").fetchall()[-1][3] == 0
        assert connection.execute("PRAGMA index_info(ix_qa_thread_canvas_updated)").fetchall() == [
            (0, 1, "scope"),
            (1, 6, "canvas_id"),
            (2, 5, "updated_at"),
            (3, 0, "id"),
        ]
