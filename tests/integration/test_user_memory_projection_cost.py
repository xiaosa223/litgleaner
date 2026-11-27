import sqlite3

import pytest
from alembic import command
from tests.integration.test_user_memory_migration import legacy

from litgleaner.domain.search_text import normalize_search_text

__all__ = ["legacy"]


@pytest.fixture(params=[6, 1000])
def projected(legacy, request):
    path, config = legacy
    with sqlite3.connect(path) as connection:
        for index in range(request.param - 1):
            connection.execute(
                "INSERT INTO canvas_node(id,canvas_id,kind,x,y,created_at,updated_at,text,tag) "
                "VALUES (?,'c','note',0,0,'t','t','Other note','idea')",
                (f"n{index}",),
            )
        connection.execute(
            "INSERT INTO canvas_edge(id,canvas_id,source_id,target_id,type,reason,"
            "created_at,updated_at) VALUES ('e','c','n','n0','support','Reason','t','t')"
        )
    command.upgrade(config, "0037")
    calls = []

    def normalize(value):
        calls.append(value)
        return normalize_search_text(value or "")

    with sqlite3.connect(path) as connection:
        connection.create_function("litgleaner_search_normalize_v1", 1, normalize)
        yield connection, calls


def _rows(connection):
    return connection.execute(
        "SELECT rowid,id,source_version,title,text FROM memory_fts WHERE kind='canvas' ORDER BY id"
    ).fetchall()


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE canvas_node SET x=x+1,y=y+1,updated_at='later'",
        "UPDATE canvas_edge SET answered=0,updated_at='later'",
        "UPDATE canvas SET updated_at='later'",
        "UPDATE canvas SET question=question,deleted_at=deleted_at,id=id",
    ],
)
def test_nonsearch_updates_do_not_write_or_normalize_fts(projected, sql):
    connection, calls = projected
    before = _rows(connection)
    changes = connection.total_changes
    updated = connection.execute(sql).rowcount
    assert connection.total_changes - changes == updated
    assert calls == []
    assert _rows(connection) == before


@pytest.mark.parametrize(
    "sql,identity,content",
    [
        ("UPDATE canvas_node SET text='Changed' WHERE id='n'", "node:n", "Changed"),
        ("UPDATE canvas_edge SET reason='Changed' WHERE id='e'", "edge:e", "Changed"),
    ],
)
def test_content_update_only_normalizes_own_projection(projected, sql, identity, content):
    connection, calls = projected
    before = [row for row in _rows(connection) if row[1] != identity]
    connection.execute(sql)
    assert calls == [None, "ＦＯＣＵＳ", content]
    assert [row for row in _rows(connection) if row[1] != identity] == before


@pytest.mark.parametrize("kind,key,content", [("node", "n", "ＮＯＴＥ"), ("edge", "e", "Reason")])
def test_identity_and_canvas_move_only_replace_own_projection(projected, kind, key, content):
    connection, calls = projected
    connection.execute("INSERT INTO canvas VALUES ('dest','topic','Destination','[]','t','t',NULL)")
    calls.clear()
    identity = f"{kind}:{key}"
    before = [row for row in _rows(connection) if row[1] != identity]
    connection.execute(f"UPDATE canvas_{kind} SET id='moved',canvas_id='dest' WHERE id=?", (key,))
    assert calls == [None, "Destination", content]
    after = _rows(connection)
    assert [row for row in after if row[1] != f"{kind}:moved"] == before
    assert any(row[1:5] == (f"{kind}:moved", "dest", "Destination", content) for row in after)


@pytest.mark.parametrize("kind,key", [("node", "n"), ("edge", "e")])
@pytest.mark.parametrize("canvas_id", ["c", "dest"])
@pytest.mark.parametrize("content", ["Replacement", " "])
def test_replace_removes_previous_projection_even_without_recursive_triggers(
    projected, kind, key, canvas_id, content
):
    connection, calls = projected
    connection.execute("PRAGMA recursive_triggers=OFF")
    connection.execute("INSERT INTO canvas VALUES ('dest','topic','Destination','[]','t','t',NULL)")
    for node_id in ("d1", "d2"):
        connection.execute(
            "INSERT INTO canvas_node(id,canvas_id,kind,x,y,created_at,updated_at,text,tag) "
            "VALUES (?,'dest','note',0,0,'t','t','Destination note','idea')",
            (node_id,),
        )
    identity = f"{kind}:{key}"
    before = [row for row in _rows(connection) if row[1] != identity]
    calls.clear()
    if kind == "node":
        connection.execute(
            "INSERT OR REPLACE INTO canvas_node"
            "(id,canvas_id,kind,x,y,created_at,updated_at,text,tag) "
            "VALUES (?,?,'note',0,0,'t','t',?,'idea')",
            (key, canvas_id, content),
        )
    else:
        source, target = ("n", "n0") if canvas_id == "c" else ("d1", "d2")
        connection.execute(
            "INSERT OR REPLACE INTO canvas_edge"
            "(id,canvas_id,source_id,target_id,type,reason,created_at,updated_at) "
            "VALUES (?,?,?,?,'support',?,'t','t')",
            (key, canvas_id, source, target, content),
        )
    after = _rows(connection)
    assert [row for row in after if row[1] != identity] == before
    actual = [row[2:] for row in after if row[1] == identity]
    title = "ＦＯＣＵＳ" if canvas_id == "c" else "Destination"
    assert actual == ([(canvas_id, title, content)] if content.strip() else [])
    assert calls == ([None, title, content] if content.strip() else [None])
