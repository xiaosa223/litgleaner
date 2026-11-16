"""Rule-based merge candidates: nullable guide_id, source column and backfill (ADR 0022).

Revision ID: 0029
Revises: 0028

The backfill pairs rows with each other, so it runs the same pure domain rule as registration
instead of a scalar SQL function.
"""

from alembic import op
from sqlalchemy import text

from litgleaner.domain.concept_keys import RULE_REASONS, rule_candidate_id, rule_pairs
from litgleaner.domain.knowledge import Concept

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

_TABLE = "concept_merge_candidate"
_STRICT = "guide_id VARCHAR NOT NULL,"
_NULLABLE = "guide_id VARCHAR,"
_SOURCE = (
    "ALTER TABLE concept_merge_candidate ADD COLUMN source VARCHAR NOT NULL DEFAULT 'model' "
    "CONSTRAINT ck_concept_merge_source CHECK "
    "((source='model' AND guide_id IS NOT NULL) OR (source='rule' AND guide_id IS NULL))"
)


def _rewrite(old: str, new: str) -> None:
    bind = op.get_bind()
    sql = bind.execute(
        text("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = :name"),
        {"name": _TABLE},
    ).scalar_one()
    if sql.count(old) != 1:
        raise RuntimeError(f"{_TABLE} 表定义与预期不符，找不到唯一的 {old!r}")
    version = int(bind.execute(text("PRAGMA schema_version")).scalar_one())
    bind.execute(text("PRAGMA writable_schema = ON"))
    try:
        bind.execute(
            text("UPDATE sqlite_master SET sql = :sql WHERE type = 'table' AND name = :name"),
            {"sql": sql.replace(old, new, 1), "name": _TABLE},
        )
        bind.execute(text(f"PRAGMA schema_version = {version + 1}"))
    finally:
        bind.execute(text("PRAGMA writable_schema = OFF"))
    problems = bind.execute(text("PRAGMA integrity_check")).scalars().all()
    if problems != ["ok"]:
        raise RuntimeError(f"修改 {_TABLE} 定义后完整性检查失败：{problems[:3]}")


def _backfill() -> None:
    bind = op.get_bind()
    concepts = [
        Concept(row.id, row.name, row.created_at)
        for row in bind.execute(text("SELECT id, name, created_at FROM concept ORDER BY id"))
    ]
    created = {item.id: item.created_at for item in concepts}
    taken = {
        frozenset((row.concept_a, row.concept_b))
        for row in bind.execute(text(f"SELECT concept_a, concept_b FROM {_TABLE}"))
    }
    for pair in rule_pairs(concepts, concepts):
        if frozenset((pair.drop, pair.keep)) in taken:
            continue
        bind.execute(
            text(
                f"INSERT INTO {_TABLE}(id, concept_a, concept_b, reason, guide_id, created_at, "
                "source) VALUES (:id, :a, :b, :reason, NULL, :at, 'rule')"
            ),
            {
                "id": rule_candidate_id(pair.drop, pair.keep),
                "a": pair.drop,
                "b": pair.keep,
                "reason": RULE_REASONS[pair.kind],
                "at": max(created[pair.drop], created[pair.keep]),
            },
        )


def upgrade() -> None:
    _rewrite(_STRICT, _NULLABLE)
    op.execute(_SOURCE)
    _backfill()


def downgrade() -> None:
    bind = op.get_bind()
    decided = bind.execute(
        text(
            f"SELECT count(*) FROM concept_decision WHERE target IN "
            f"(SELECT id FROM {_TABLE} WHERE source = 'rule')"
        )
    ).scalar_one()
    if decided:
        raise RuntimeError(
            "用户已经处理过规则产生的合并候选，降级会丢失这些决定；先备份并确认后再处理"
        )
    op.execute(f"DROP TRIGGER {_TABLE}_no_delete")
    op.execute(f"DELETE FROM {_TABLE} WHERE source = 'rule'")
    op.execute(
        f"CREATE TRIGGER {_TABLE}_no_delete BEFORE DELETE ON {_TABLE} "
        f"BEGIN SELECT RAISE(ABORT, '{_TABLE}_immutable'); END"
    )
    op.execute(f"ALTER TABLE {_TABLE} DROP COLUMN source")
    _rewrite(_NULLABLE, _STRICT)
