"""Store native structured fulltext alongside PDF.

Revision ID: 0033
Revises: 0032
"""

from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None

_COLUMNS = ("source_sha256", "source_format", "source_provider")
_FORMAT_CHECK = (
    "CONSTRAINT ck_fulltext_source_format CHECK "
    "(source_format IS NULL OR source_format IN ('html', 'jats_xml'))"
)


def upgrade() -> None:
    for name in _COLUMNS:
        constraint = f" {_FORMAT_CHECK}" if name == "source_format" else ""
        op.execute(f"ALTER TABLE fulltext ADD COLUMN {name} VARCHAR{constraint}")


def downgrade() -> None:
    for name in reversed(_COLUMNS):
        op.execute(f"ALTER TABLE fulltext DROP COLUMN {name}")
