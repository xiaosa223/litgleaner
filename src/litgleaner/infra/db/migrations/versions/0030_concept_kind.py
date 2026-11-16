"""Concept type per paper occurrence (ADR 0022): nullable, closed set of values.

Revision ID: 0030
Revises: 0029
"""

from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE concept_occurrence ADD COLUMN kind VARCHAR CONSTRAINT ck_concept_kind CHECK "
        "(kind IS NULL OR kind IN ('method','dataset','metric','task','theory','tool','other'))"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE concept_occurrence DROP COLUMN kind")
