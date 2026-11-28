from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Table,
    Text,
    UniqueConstraint,
)


def define_mentions(metadata: MetaData) -> tuple[Table, Table]:
    notes = Table(
        "concept_note",
        metadata,
        Column("id", Text, primary_key=True),
        Column("concept_id", Text, ForeignKey("concept.id"), nullable=False),
        Column("body", Text, nullable=False),
        Column("revision", Integer, nullable=False),
        Column("created_at", Text, nullable=False),
        UniqueConstraint("concept_id", "revision"),
        Index("ix_concept_note_concept_rev", "concept_id", "revision"),
    )
    mentions = Table(
        "paper_mention",
        metadata,
        Column("id", Text, primary_key=True),
        Column("source_kind", Text, nullable=False),
        Column("source_id", Text, nullable=False),
        Column("source_paper_id", Text, ForeignKey("paper.id"), nullable=False),
        Column("page", Integer),
        Column("target_paper_id", Text, ForeignKey("paper.id"), nullable=False),
        Column("matched_term", Text, nullable=False),
        Column("snippet", Text, nullable=False),
        Column("created_at", Text, nullable=False),
        CheckConstraint("source_kind IN ('paper_body', 'annotation', 'answer_card')"),
        CheckConstraint("source_paper_id <> target_paper_id"),
        Index("ix_paper_mention_source", "source_paper_id"),
        Index("ix_paper_mention_target", "target_paper_id"),
    )
    return notes, mentions
