"""Add concept note revisions and deterministic paper mentions."""

import sqlalchemy as sa
from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "concept_note",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("concept_id", sa.Text, sa.ForeignKey("concept.id"), nullable=False),
        sa.Column("body", sa.Text, nullable=False),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("created_at", sa.Text, nullable=False),
        sa.UniqueConstraint("concept_id", "revision"),
    )
    op.create_index("ix_concept_note_concept_rev", "concept_note", ["concept_id", "revision"])
    op.create_table(
        "paper_mention",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("source_kind", sa.Text, nullable=False),
        sa.Column("source_id", sa.Text, nullable=False),
        sa.Column("source_paper_id", sa.Text, sa.ForeignKey("paper.id"), nullable=False),
        sa.Column("page", sa.Integer),
        sa.Column("target_paper_id", sa.Text, sa.ForeignKey("paper.id"), nullable=False),
        sa.Column("matched_term", sa.Text, nullable=False),
        sa.Column("snippet", sa.Text, nullable=False),
        sa.Column("created_at", sa.Text, nullable=False),
        sa.CheckConstraint("source_kind IN ('paper_body', 'annotation', 'answer_card')"),
        sa.CheckConstraint("source_paper_id <> target_paper_id"),
    )
    op.create_index("ix_paper_mention_source", "paper_mention", ["source_paper_id"])
    op.create_index("ix_paper_mention_target", "paper_mention", ["target_paper_id"])


def downgrade() -> None:
    op.drop_table("paper_mention")
    op.drop_table("concept_note")
