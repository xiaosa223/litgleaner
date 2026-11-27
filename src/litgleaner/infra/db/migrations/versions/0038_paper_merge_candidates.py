"""Add paper merge review candidates."""

import sqlalchemy as sa
from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "merge_candidate",
        sa.Column("id", sa.Text, primary_key=True),
        sa.Column("source_paper_id", sa.Text, sa.ForeignKey("paper.id"), nullable=False),
        sa.Column("target_paper_id", sa.Text, sa.ForeignKey("paper.id"), nullable=False),
        sa.Column("reason", sa.Text, nullable=False),
        sa.Column("score", sa.REAL, nullable=False),
        sa.Column("status", sa.Text, nullable=False),
        sa.Column("created_at", sa.Text, nullable=False),
        sa.Column("decided_at", sa.Text),
        sa.Column("detail", sa.Text),
        sa.UniqueConstraint("source_paper_id", "target_paper_id", name="uq_merge_candidate_pair"),
        sa.CheckConstraint(
            "source_paper_id <> target_paper_id", name="ck_merge_candidate_distinct"
        ),
        sa.CheckConstraint(
            "reason IN ('same_title', 'fuzzy_title_author', 'fuzzy_title_year', 'alias_conflict')",
            name="ck_merge_candidate_reason",
        ),
        sa.CheckConstraint("score >= 0 AND score <= 1", name="ck_merge_candidate_score"),
        sa.CheckConstraint(
            "(status = 'pending' AND decided_at IS NULL) OR "
            "(status IN ('accepted', 'rejected', 'undone') AND decided_at IS NOT NULL)",
            name="ck_merge_candidate_decision",
        ),
        sa.CheckConstraint(
            "detail IS NULL OR json_valid(detail)", name="ck_merge_candidate_detail"
        ),
    )
    op.create_index(
        "ix_merge_candidate_status_created_at", "merge_candidate", ["status", "created_at"]
    )


def downgrade() -> None:
    if op.get_bind().exec_driver_sql("SELECT 1 FROM merge_candidate LIMIT 1").first():
        raise RuntimeError("数据库中已有论文合并候选，降级会丢失这些记录")
    op.drop_table("merge_candidate")
