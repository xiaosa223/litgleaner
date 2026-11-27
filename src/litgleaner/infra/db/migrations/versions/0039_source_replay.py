"""Record completed offline source replays per decoder version."""

import sqlite3
from typing import cast

import sqlalchemy as sa
from alembic import op

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None


def upgrade() -> None:
    _begin()
    op.create_table(
        "source_replay_completion",
        sa.Column(
            "attempt_id",
            sa.String,
            sa.ForeignKey("source_capture_attempt.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("decoder_version", sa.String, primary_key=True),
        sa.Column("completed_at", sa.String, nullable=False),
        sa.CheckConstraint("length(trim(decoder_version))>0"),
        sa.CheckConstraint("length(trim(completed_at))>0"),
    )


def downgrade() -> None:
    _begin()
    op.drop_table("source_replay_completion")


def _begin() -> None:
    connection = op.get_bind()
    raw = cast(sqlite3.Connection, connection.connection.driver_connection)
    if not raw.in_transaction:
        connection.exec_driver_sql("BEGIN IMMEDIATE")
