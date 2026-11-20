"""Open venue metrics snapshot keyed by ISSN-L.

Revision ID: 0034
Revises: 0033
"""

import sqlalchemy as sa
from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "venue_snapshot",
        sa.Column("issn_l", sa.String(), primary_key=True),
        sa.Column("issns", sa.Text(), nullable=False),
        sa.Column("display_name", sa.String()),
        sa.Column("publisher", sa.String()),
        sa.Column("is_in_doaj", sa.Boolean()),
        sa.Column("is_core", sa.Boolean()),
        sa.Column("h_index", sa.Integer()),
        sa.Column("two_year_mean_citedness", sa.Float()),
        sa.Column("source", sa.String(), nullable=False),
        sa.Column("fetched_at", sa.String(), nullable=False),
        sa.CheckConstraint(
            "CASE WHEN json_valid(issns) THEN json_type(issns)='array' ELSE 0 END",
            name="ck_venue_snapshot_issns",
        ),
        sa.CheckConstraint("length(trim(source))>0", name="ck_venue_snapshot_source"),
        sa.CheckConstraint("length(trim(fetched_at))>0", name="ck_venue_snapshot_fetched_at"),
    )
    op.create_index("ix_venue_snapshot_fetched_at", "venue_snapshot", ["fetched_at"])


def downgrade() -> None:
    op.drop_index("ix_venue_snapshot_fetched_at", table_name="venue_snapshot")
    op.drop_table("venue_snapshot")
