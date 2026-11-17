"""Allow one null-to-known concept kind fill while preserving all original facts.

Revision ID: 0031
Revises: 0030
"""

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None

_TRIGGER = "knowledge_immutable_concept_occurrence"
_FACTS = (
    "concept_id",
    "paper_id",
    "role",
    "definition",
    "page",
    "bbox",
    "verified",
    "input_hash",
    "producer_version",
    "created_at",
)


def _create(condition: str = "") -> None:
    op.get_bind().exec_driver_sql(
        f"CREATE TRIGGER {_TRIGGER} BEFORE UPDATE ON concept_occurrence "
        f"{condition + ' ' if condition else ''}"
        "BEGIN SELECT RAISE(ABORT, 'knowledge_fact_immutable'); END"
    )


def upgrade() -> None:
    op.get_bind().exec_driver_sql(f"DROP TRIGGER {_TRIGGER}")
    same = " AND ".join(f"NEW.{column} IS OLD.{column}" for column in _FACTS)
    _create(f"WHEN NOT (OLD.kind IS NULL AND NEW.kind IS NOT NULL AND {same})")


def downgrade() -> None:
    op.get_bind().exec_driver_sql(f"DROP TRIGGER {_TRIGGER}")
    _create()
