"""Reversible paper identity review schema."""

from sqlalchemy import (
    REAL,
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
)


def define_merge_candidate(metadata: MetaData) -> Table:
    return Table(
        "merge_candidate",
        metadata,
        Column("id", Text, primary_key=True),
        Column("source_paper_id", Text, ForeignKey("paper.id"), nullable=False),
        Column("target_paper_id", Text, ForeignKey("paper.id"), nullable=False),
        Column("reason", Text, nullable=False),
        Column("score", REAL, nullable=False),
        Column("status", Text, nullable=False),
        Column("created_at", Text, nullable=False),
        Column("decided_at", Text),
        Column("detail", Text),
        UniqueConstraint("source_paper_id", "target_paper_id", name="uq_merge_candidate_pair"),
        CheckConstraint("source_paper_id <> target_paper_id", name="ck_merge_candidate_distinct"),
        CheckConstraint(
            "reason IN ('same_title', 'fuzzy_title_author', 'fuzzy_title_year', 'alias_conflict')",
            name="ck_merge_candidate_reason",
        ),
        CheckConstraint("score >= 0 AND score <= 1", name="ck_merge_candidate_score"),
        CheckConstraint(
            "(status = 'pending' AND decided_at IS NULL) OR "
            "(status IN ('accepted', 'rejected', 'undone') AND decided_at IS NOT NULL)",
            name="ck_merge_candidate_decision",
        ),
        CheckConstraint("detail IS NULL OR json_valid(detail)", name="ck_merge_candidate_detail"),
        Index("ix_merge_candidate_status_created_at", "status", "created_at"),
    )
