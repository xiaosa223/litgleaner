"""Canvas and answer-card memory projections plus canvas QA scope."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from typing import cast

import sqlalchemy as sa
from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None

_COLUMNS = "kind,id,paper_id,page,authorship,source_version,title,text"
_FUNCTION = "litgleaner_search_normalize_v1"


def _projection(body: str) -> str:
    prefix = f"INSERT INTO memory_fts({_COLUMNS}) "
    statements = []
    for raw_statement in body.split(";"):
        if not raw_statement.strip():
            continue
        statement = raw_statement
        if raw_statement.startswith(prefix):
            original = raw_statement[len(prefix) :]
            statement = (
                f"INSERT INTO memory_fts({_COLUMNS},search_title,search_text) "
                f"SELECT projected.*,{_FUNCTION}(projected.title),"
                f"{_FUNCTION}(projected.text) FROM (WITH projected({_COLUMNS}) AS "
                f"({original}) SELECT * FROM projected) AS projected"
            )
        statements.append(statement + ";")
    return f"SELECT {_FUNCTION}(NULL);" + "".join(statements)


def _execute(sql: str) -> None:
    op.get_bind().exec_driver_sql(sql)


@contextmanager
def _thread_rebuild() -> Iterator[None]:
    raw = cast(sqlite3.Connection, op.get_bind().connection.driver_connection)
    if not raw.in_transaction:
        _execute("BEGIN IMMEDIATE")
    with op.get_bind().begin_nested():
        triggers = (
            op.get_bind()
            .exec_driver_sql(
                "SELECT name,sql FROM sqlite_master WHERE type='trigger' "
                "AND (tbl_name='qa_thread' OR name='qa_validate_thread') ORDER BY name"
            )
            .all()
        )
        for name, _ in triggers:
            _execute(f'DROP TRIGGER "{name}"')
        yield
        for _, sql in triggers:
            _execute(sql)


def _memory_body() -> str:
    return (
        "DELETE FROM memory_fts WHERE kind='answer_card' AND id=old.id;"
        "INSERT INTO memory_fts(kind,id,paper_id,page,authorship,source_version,title,text) "
        "SELECT 'answer_card',new.id,new.paper_id,NULL,'user','','',new.text;"
    )


def _canvas_insert(kind: str, condition: str) -> str:
    content = "r.text || coalesce(char(10) || r.change_mind, '')" if kind == "node" else "r.reason"
    eligible = (
        "r.kind='note' AND length(trim(r.text)) > 0"
        if kind == "node"
        else ("r.reason IS NOT NULL AND length(trim(r.reason)) > 0")
    )
    return (
        f"INSERT INTO memory_fts({_COLUMNS}) "
        f"SELECT 'canvas','{kind}:' || r.id,'',NULL,'user',c.id,c.question,{content} "
        f"FROM canvas_{kind} r JOIN canvas c ON c.id=r.canvas_id WHERE {condition} "
        f"AND c.deleted_at IS NULL AND r.deleted_at IS NULL AND {eligible};"
    )


def _canvas_body(canvas_id: str) -> str:
    return (
        f"DELETE FROM memory_fts WHERE kind='canvas' AND source_version={canvas_id};"
        + _canvas_insert("node", f"c.id={canvas_id}")
        + _canvas_insert("edge", f"c.id={canvas_id}")
    )


def _trigger(name: str, event: str, table: str, body: str, *, when: str = "") -> None:
    guard = f"WHEN {when} " if when else ""
    _execute(
        f"CREATE TRIGGER {name} AFTER {event} ON {table} "
        f"FOR EACH ROW {guard}BEGIN {_projection(body)} END"
    )


def _answer_triggers() -> None:
    _trigger(
        "memory_answer_card_insert",
        "INSERT",
        "answer_card",
        _memory_body().replace("old.id", "new.id"),
    )
    _trigger("memory_answer_card_update", "UPDATE", "answer_card", _memory_body())
    _trigger(
        "memory_answer_card_delete",
        "DELETE",
        "answer_card",
        "DELETE FROM memory_fts WHERE kind='answer_card' AND id=old.id;",
    )


def _child_triggers() -> None:
    for name, fields in (
        ("node", ("id", "canvas_id", "kind", "text", "change_mind", "deleted_at")),
        ("edge", ("id", "canvas_id", "reason", "deleted_at")),
    ):
        cleanup = (
            f"DELETE FROM memory_fts WHERE kind='canvas' AND id='{name}:' || old.id "
            "AND source_version=old.canvas_id;"
        )
        insert = _canvas_insert(name, "r.id=new.id AND r.canvas_id=new.canvas_id")
        _trigger(
            f"memory_{name}_insert",
            "INSERT",
            f"canvas_{name}",
            f"DELETE FROM memory_fts WHERE kind='canvas' AND id='{name}:' || new.id;" + insert,
        )
        _trigger(
            f"memory_{name}_update",
            "UPDATE",
            f"canvas_{name}",
            cleanup + insert,
            when=" OR ".join(f"old.{field} IS NOT new.{field}" for field in fields),
        )
        _trigger(
            f"memory_{name}_delete",
            "DELETE",
            f"canvas_{name}",
            cleanup,
        )


def _canvas_triggers() -> None:
    _child_triggers()
    _trigger(
        "memory_canvas_insert",
        "INSERT",
        "canvas",
        _canvas_body("new.id"),
    )
    _trigger(
        "memory_canvas_update",
        "UPDATE",
        "canvas",
        "DELETE FROM memory_fts WHERE kind='canvas' AND source_version=old.id;"
        + _canvas_body("new.id"),
        when="old.id IS NOT new.id OR old.question IS NOT new.question "
        "OR old.deleted_at IS NOT new.deleted_at",
    )
    _trigger(
        "memory_canvas_delete",
        "DELETE",
        "canvas",
        "DELETE FROM memory_fts WHERE kind='canvas' AND source_version=old.id;",
    )


def _upgrade_threads() -> None:
    with op.batch_alter_table("qa_thread") as batch:
        batch.add_column(sa.Column("canvas_id", sa.String, nullable=True))
        batch.create_foreign_key("fk_qa_thread_canvas", "canvas", ["canvas_id"], ["id"])
        batch.drop_constraint("ck_qa_thread_scope", type_="check")
        batch.create_check_constraint(
            "ck_qa_thread_scope",
            "(scope = 'paper' AND paper_id IS NOT NULL AND canvas_id IS NULL) OR "
            "(scope = 'library' AND paper_id IS NULL AND canvas_id IS NULL) OR "
            "(scope = 'canvas' AND paper_id IS NULL AND canvas_id IS NOT NULL)",
        )
    op.create_index(
        "ix_qa_thread_canvas_updated", "qa_thread", ["scope", "canvas_id", "updated_at", "id"]
    )


def _backfill() -> None:
    body = _projection(
        "INSERT INTO memory_fts(kind,id,paper_id,page,authorship,source_version,title,text) "
        "SELECT 'answer_card',id,paper_id,NULL,'user','','',text FROM answer_card;"
        "INSERT INTO memory_fts(kind,id,paper_id,page,authorship,source_version,title,text) "
        "SELECT 'canvas','node:' || n.id,'',NULL,'user',c.id,c.question,"
        "n.text || coalesce(char(10) || n.change_mind, '') FROM canvas_node n "
        "JOIN canvas c ON c.id=n.canvas_id WHERE c.deleted_at IS NULL "
        "AND n.deleted_at IS NULL AND n.kind='note' AND length(trim(n.text)) > 0;"
        "INSERT INTO memory_fts(kind,id,paper_id,page,authorship,source_version,title,text) "
        "SELECT 'canvas','edge:' || e.id,'',NULL,'user',c.id,c.question,e.reason "
        "FROM canvas_edge e JOIN canvas c ON c.id=e.canvas_id WHERE c.deleted_at IS NULL "
        "AND e.deleted_at IS NULL AND e.reason IS NOT NULL AND length(trim(e.reason)) > 0;"
    )
    for statement in body.split(";"):
        if statement.strip():
            _execute(statement)


def upgrade() -> None:
    with _thread_rebuild():
        _upgrade_threads()
        _backfill()
        _answer_triggers()
        _canvas_triggers()


def _remove_projections() -> None:
    for name in (
        "answer_card_insert",
        "answer_card_update",
        "answer_card_delete",
        "node_insert",
        "node_update",
        "node_delete",
        "edge_insert",
        "edge_update",
        "edge_delete",
        "canvas_insert",
        "canvas_update",
        "canvas_delete",
    ):
        _execute(f"DROP TRIGGER memory_{name}")
    _execute("DELETE FROM memory_fts WHERE kind IN ('answer_card','canvas')")


def _restore_threads() -> None:
    rows = (
        op.get_bind()
        .exec_driver_sql(
            "SELECT rowid,id,scope,paper_id,title,created_at,updated_at FROM qa_thread"
        )
        .all()
    )
    _execute("DROP TABLE qa_thread")
    op.create_table(
        "qa_thread",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("scope", sa.String, nullable=False),
        sa.Column("paper_id", sa.String, sa.ForeignKey("paper.id")),
        sa.Column("title", sa.Text, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("updated_at", sa.String, nullable=False),
        sa.CheckConstraint(
            "(scope = 'paper' AND paper_id IS NOT NULL) OR "
            "(scope = 'library' AND paper_id IS NULL)",
            name="ck_qa_thread_scope",
        ),
    )
    for row in rows:
        op.get_bind().exec_driver_sql(
            "INSERT INTO qa_thread(rowid,id,scope,paper_id,title,created_at,updated_at) "
            "VALUES (?,?,?,?,?,?,?)",
            tuple(row),
        )
    op.create_index(
        "ix_qa_thread_scope_updated", "qa_thread", ["scope", "paper_id", "updated_at", "id"]
    )


def downgrade() -> None:
    with _thread_rebuild():
        if (
            op.get_bind()
            .exec_driver_sql("SELECT 1 FROM qa_thread WHERE scope='canvas' LIMIT 1")
            .first()
        ):
            raise ValueError("cannot downgrade while canvas QA threads exist")
        _remove_projections()
        _restore_threads()
