"""发表载体的开放指标快照，按 ISSN-L 只保留最新一次（ADR 0026）。"""

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Column,
    Float,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
)


def define_venue_snapshot(metadata: MetaData) -> Table:
    return Table(
        "venue_snapshot",
        metadata,
        Column("issn_l", String, primary_key=True),
        Column("issns", Text, nullable=False),
        Column("display_name", String),
        Column("publisher", String),
        Column("is_in_doaj", Boolean),
        Column("is_core", Boolean),
        Column("h_index", Integer),
        Column("two_year_mean_citedness", Float),
        Column("source", String, nullable=False),
        Column("fetched_at", String, nullable=False),
        CheckConstraint(
            "CASE WHEN json_valid(issns) THEN json_type(issns)='array' ELSE 0 END",
            name="ck_venue_snapshot_issns",
        ),
        CheckConstraint("length(trim(source))>0", name="ck_venue_snapshot_source"),
        CheckConstraint("length(trim(fetched_at))>0", name="ck_venue_snapshot_fetched_at"),
        Index("ix_venue_snapshot_fetched_at", "fetched_at"),
    )
