"""Allow user stances track and dismiss in mastery_event (ADR 0022).

Revision ID: 0028
Revises: 0027

Same in-place definition rewrite as 0025: append-only triggers, indexes and rows stay as they are.
"""

from alembic import op
from sqlalchemy import text

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None

_REVIEW = "rating IN ('remembered','fuzzy','forgot'))"
_STANCE = (
    " OR (kind IN ('track','dismiss') AND level IS NULL AND rating IS NULL "
    "AND verdict IS NULL AND question_kind IS NULL AND overall IS NULL)"
)


def _rewrite(old: str, new: str) -> None:
    bind = op.get_bind()
    sql = bind.execute(
        text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'mastery_event'")
    ).scalar_one()
    if sql.count(old) != 1:
        raise RuntimeError(f"mastery_event 表定义与预期不符，找不到唯一的 {old!r}")
    version = int(bind.execute(text("PRAGMA schema_version")).scalar_one())
    bind.execute(text("PRAGMA writable_schema = ON"))
    try:
        bind.execute(
            text(
                "UPDATE sqlite_master SET sql = :sql "
                "WHERE type = 'table' AND name = 'mastery_event'"
            ),
            {"sql": sql.replace(old, new, 1)},
        )
        bind.execute(text(f"PRAGMA schema_version = {version + 1}"))
    finally:
        bind.execute(text("PRAGMA writable_schema = OFF"))
    problems = bind.execute(text("PRAGMA integrity_check")).scalars().all()
    if problems != ["ok"]:
        raise RuntimeError(f"修改 mastery_event 定义后完整性检查失败：{problems[:3]}")


def upgrade() -> None:
    _rewrite(_REVIEW, _REVIEW + _STANCE)


def downgrade() -> None:
    stances = op.get_bind().execute(
        text("SELECT count(*) FROM mastery_event WHERE kind IN ('track','dismiss')")
    )
    if stances.scalar_one():
        raise RuntimeError(
            "mastery_event 里已有 track/dismiss 记录，降级会丢失用户的表态；先备份并确认后再处理"
        )
    _rewrite(_REVIEW + _STANCE, _REVIEW)
