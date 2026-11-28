"""Audit trail and human-reviewed public delivery."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy import text

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None

_OLD_KIND = "kind IN ('guide')"
_NEW_KIND = "kind IN ('guide', 'principle')"


def _delete_principles(bind: sa.Connection) -> None:
    count = bind.execute(text("SELECT count(*) FROM explanation WHERE kind = 'principle'")).scalar()
    if not count:
        return
    triggers = bind.exec_driver_sql(
        "SELECT name, sql FROM sqlite_master WHERE type='trigger' AND tbl_name='explanation'"
    ).all()
    for name, _sql in triggers:
        bind.exec_driver_sql(f'DROP TRIGGER "{name}"')
    bind.exec_driver_sql("DELETE FROM explanation WHERE kind='principle'")
    for _name, sql in triggers:
        bind.exec_driver_sql(sql)


def _rewrite_explanation(old: str, new: str) -> None:
    bind = op.get_bind()
    sql = bind.execute(
        text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'explanation'")
    ).scalar_one()
    if sql.count(old) != 1:
        raise RuntimeError(f"explanation 表定义与预期不符，找不到唯一的 {old!r}")
    version = int(bind.execute(text("PRAGMA schema_version")).scalar_one())
    bind.execute(text("PRAGMA writable_schema = ON"))
    try:
        bind.execute(
            text(
                "UPDATE sqlite_master SET sql = :sql WHERE type = 'table' AND name = 'explanation'"
            ),
            {"sql": sql.replace(old, new, 1)},
        )
        bind.execute(text(f"PRAGMA schema_version = {version + 1}"))
    finally:
        bind.execute(text("PRAGMA writable_schema = OFF"))
    problems = bind.execute(text("PRAGMA integrity_check")).scalars().all()
    if problems != ["ok"]:
        raise RuntimeError(f"修改 explanation 定义后完整性检查失败：{problems[:3]}")


def upgrade() -> None:
    _rewrite_explanation(_OLD_KIND, _NEW_KIND)
    op.create_table(
        "miss_log",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("topic_id", sa.String, nullable=False),
        sa.Column("identifier", sa.String, nullable=False),
        sa.Column("reason", sa.String, nullable=False),
        sa.Column("detail", sa.Text, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
    )
    op.create_index("ix_miss_log_topic_created", "miss_log", ["topic_id", "created_at"])
    for event in ("UPDATE", "DELETE"):
        op.get_bind().exec_driver_sql(
            f"CREATE TRIGGER miss_log_no_{event.lower()} BEFORE {event} ON miss_log "
            "BEGIN SELECT RAISE(ABORT, 'miss_log_immutable'); END"
        )
    op.create_table(
        "public_review",
        sa.Column("id", sa.String, primary_key=True),
        sa.Column("digest_id", sa.String, sa.ForeignKey("digest.id"), nullable=False),
        sa.Column("channel", sa.String, nullable=False),
        sa.Column("topic_id", sa.String, nullable=False),
        sa.Column("rendered_title", sa.Text, nullable=False),
        sa.Column("rendered_body", sa.Text, nullable=False),
        sa.Column("status", sa.String, nullable=False),
        sa.Column("created_at", sa.String, nullable=False),
        sa.Column("decided_at", sa.String),
        sa.CheckConstraint(
            "status IN ('pending','approved','rejected')", name="ck_public_review_status"
        ),
    )
    op.create_index("ix_public_review_status_created", "public_review", ["status", "created_at"])


def downgrade() -> None:
    op.drop_table("public_review")
    op.drop_table("miss_log")
    _delete_principles(op.get_bind())
    _rewrite_explanation(_NEW_KIND, _OLD_KIND)
