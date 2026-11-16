import sqlite3
from collections.abc import Sequence
from typing import cast

import sqlalchemy as sa
from alembic import op
from ulid import ULID

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None

_COLUMNS = "id,paper_id,role,parent_id,request_id,text,page,data,created_at"


def _execute(sql: str) -> None:
    op.get_bind().exec_driver_sql(sql)


def _begin() -> None:
    raw = cast(sqlite3.Connection, op.get_bind().connection.driver_connection)
    if not raw.in_transaction:
        _execute("BEGIN IMMEDIATE")


def _create_threads() -> None:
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
    op.create_index(
        "ix_qa_thread_scope_updated", "qa_thread", ["scope", "paper_id", "updated_at", "id"]
    )
    rows = (
        op.get_bind()
        .exec_driver_sql(
            "SELECT paper_id,min(created_at),max(created_at) FROM qa_message GROUP BY paper_id"
        )
        .all()
    )
    for paper_id, created_at, updated_at in rows:
        title = (
            op.get_bind()
            .exec_driver_sql(
                "SELECT substr(text,1,30) FROM qa_message WHERE paper_id=? AND role='question' "
                "ORDER BY created_at,id LIMIT 1",
                (paper_id,),
            )
            .scalar_one()
        )
        op.get_bind().exec_driver_sql(
            "INSERT INTO qa_thread VALUES (?,'paper',?,?,?,?)",
            (str(ULID()), paper_id, title, created_at, updated_at),
        )


def _create_messages(*, threaded: bool) -> None:
    extra = ",thread_id VARCHAR NOT NULL REFERENCES qa_thread(id)" if threaded else ""
    paper_null = "" if threaded else " NOT NULL"
    identity = "thread_id" if threaded else "paper_id"
    _execute(
        "CREATE TABLE qa_message_copy (id VARCHAR PRIMARY KEY NOT NULL,"
        f"paper_id VARCHAR{paper_null} REFERENCES paper(id),role VARCHAR NOT NULL,"
        "parent_id VARCHAR REFERENCES qa_message(id),request_id VARCHAR,text TEXT NOT NULL,"
        f"page INTEGER,data TEXT NOT NULL,created_at VARCHAR NOT NULL{extra},"
        f"CONSTRAINT uq_qa_question_request UNIQUE ({identity},request_id),"
        "CONSTRAINT uq_qa_answer_parent UNIQUE (parent_id),"
        "CONSTRAINT ck_qa_role_fields CHECK ((role='question' AND parent_id IS NULL "
        "AND request_id IS NOT NULL AND length(trim(request_id))>0) OR "
        "(role='answer' AND parent_id IS NOT NULL AND request_id IS NULL)),"
        "CONSTRAINT ck_qa_text CHECK (length(trim(text))>0),"
        "CONSTRAINT ck_qa_page CHECK (page IS NULL OR (typeof(page)='integer' AND page>=0)),"
        "CONSTRAINT ck_qa_data CHECK (json_valid(data)))"
    )


def _triggers(*, threaded: bool) -> None:
    if not threaded:
        return
    _execute(
        "CREATE TRIGGER qa_validate_thread BEFORE INSERT ON qa_message "
        "WHEN new.role='question' AND NOT EXISTS (SELECT 1 FROM qa_thread WHERE id=new.thread_id "
        "AND paper_id IS new.paper_id) "
        "BEGIN SELECT RAISE(ABORT, 'qa_thread_invalid'); END"
    )


def _replace(*, threaded: bool) -> None:
    triggers = (
        op.get_bind()
        .exec_driver_sql(
            "SELECT name,sql FROM sqlite_master WHERE type='trigger' "
            "AND (tbl_name='qa_message' OR name LIKE 'qa_annotation_%') ORDER BY name"
        )
        .all()
    )
    for name, _ in triggers:
        _execute(f"DROP TRIGGER {name}")
    _create_messages(threaded=threaded)
    if threaded:
        _execute(
            f"INSERT INTO qa_message_copy(rowid,{_COLUMNS},thread_id) "
            f"SELECT q.rowid,{','.join('q.' + col for col in _COLUMNS.split(','))},t.id "
            "FROM qa_message q JOIN qa_thread t ON t.paper_id=q.paper_id ORDER BY q.rowid"
        )
    else:
        _execute(
            f"INSERT INTO qa_message_copy(rowid,{_COLUMNS}) "
            f"SELECT rowid,{_COLUMNS} FROM qa_message ORDER BY rowid"
        )
    _execute("DROP TABLE qa_message")
    _execute("ALTER TABLE qa_message_copy RENAME TO qa_message")
    op.create_index("ix_qa_paper_created", "qa_message", ["paper_id", "created_at", "id"])
    if threaded:
        op.create_index("ix_qa_thread_created", "qa_message", ["thread_id", "created_at", "id"])
    _restore_triggers([(str(row[0]), str(row[1])) for row in triggers], threaded=threaded)
    _triggers(threaded=threaded)


def _restore_triggers(triggers: Sequence[tuple[str, str]], *, threaded: bool) -> None:
    for name, original in triggers:
        if name == "qa_validate_thread":
            continue
        sql = str(original)
        if threaded and name == "qa_validate_identity":
            sql = sql.replace(
                "role IS NOT new.role OR",
                "thread_id IS NOT new.thread_id OR role IS NOT new.role OR",
            )
        if threaded and name == "qa_validate_parent":
            sql = sql.replace(
                "paper_id=new.paper_id", "paper_id IS new.paper_id AND thread_id=new.thread_id"
            )
        if not threaded:
            sql = sql.replace("thread_id IS NOT new.thread_id OR ", "")
            sql = sql.replace(
                "paper_id IS new.paper_id AND thread_id=new.thread_id", "paper_id=new.paper_id"
            )
        _execute(sql)


def upgrade() -> None:
    _begin()
    with op.get_bind().begin_nested():
        _create_threads()
        _replace(threaded=True)


def downgrade() -> None:
    _begin()
    if (
        op.get_bind()
        .exec_driver_sql("SELECT 1 FROM qa_message WHERE paper_id IS NULL LIMIT 1")
        .first()
    ):
        raise ValueError("全库问答无法降级为按论文问答，请先备份并迁移全库记录")
    collisions = (
        op.get_bind()
        .exec_driver_sql(
            "SELECT 1 FROM qa_message WHERE role='question' "
            "GROUP BY paper_id,request_id HAVING count(*)>1 LIMIT 1"
        )
        .first()
    )
    if collisions:
        raise ValueError("同篇论文的多个会话复用了 request_id，无法无损降级")
    with op.get_bind().begin_nested():
        _replace(threaded=False)
        op.drop_table("qa_thread")
