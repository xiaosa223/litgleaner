from sqlalchemy import CheckConstraint, Column, ForeignKey, Index, MetaData, String, Table, Text


def define_audit_tables(metadata: MetaData) -> tuple[Table, Table]:
    miss = Table(
        "miss_log",
        metadata,
        Column("id", String, primary_key=True),
        Column("topic_id", String, nullable=False),
        Column("identifier", String, nullable=False),
        Column("reason", String, nullable=False),
        Column("detail", Text, nullable=False),
        Column("created_at", String, nullable=False),
        Index("ix_miss_log_topic_created", "topic_id", "created_at"),
    )
    review = Table(
        "public_review",
        metadata,
        Column("id", String, primary_key=True),
        Column("digest_id", String, ForeignKey("digest.id"), nullable=False),
        Column("channel", String, nullable=False),
        Column("topic_id", String, nullable=False),
        Column("rendered_title", Text, nullable=False),
        Column("rendered_body", Text, nullable=False),
        Column("status", String, nullable=False),
        Column("created_at", String, nullable=False),
        Column("decided_at", String),
        CheckConstraint(
            "status IN ('pending','approved','rejected')", name="ck_public_review_status"
        ),
        Index("ix_public_review_status_created", "status", "created_at"),
    )
    return miss, review
