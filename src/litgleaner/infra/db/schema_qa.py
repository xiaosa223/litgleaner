from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
)


def define_thread(metadata: MetaData) -> Table:
    return Table(
        "qa_thread",
        metadata,
        Column("id", String, primary_key=True),
        Column("scope", String, nullable=False),
        Column("paper_id", String, ForeignKey("paper.id"), nullable=True),
        Column(
            "canvas_id",
            String,
            ForeignKey("canvas.id", name="fk_qa_thread_canvas"),
            nullable=True,
        ),
        Column("title", Text, nullable=False),
        Column("created_at", String, nullable=False),
        Column("updated_at", String, nullable=False),
        CheckConstraint(
            "(scope = 'paper' AND paper_id IS NOT NULL AND canvas_id IS NULL) OR "
            "(scope = 'library' AND paper_id IS NULL AND canvas_id IS NULL) OR "
            "(scope = 'canvas' AND paper_id IS NULL AND canvas_id IS NOT NULL)",
            name="ck_qa_thread_scope",
        ),
        Index("ix_qa_thread_scope_updated", "scope", "paper_id", "updated_at", "id"),
        Index("ix_qa_thread_canvas_updated", "scope", "canvas_id", "updated_at", "id"),
    )


def define_messages(metadata: MetaData) -> Table:
    return Table(
        "qa_message",
        metadata,
        Column("id", String, primary_key=True),
        Column("paper_id", String, ForeignKey("paper.id"), nullable=True),
        Column("thread_id", String, ForeignKey("qa_thread.id"), nullable=False),
        Column("role", String, nullable=False),
        Column("parent_id", String, ForeignKey("qa_message.id")),
        Column("request_id", String),
        Column("text", Text, nullable=False),
        Column("page", Integer),
        Column("data", Text, nullable=False),
        Column("created_at", String, nullable=False),
        UniqueConstraint("thread_id", "request_id", name="uq_qa_question_request"),
        UniqueConstraint("parent_id", name="uq_qa_answer_parent"),
        CheckConstraint(
            "(role = 'question' AND parent_id IS NULL AND request_id IS NOT NULL "
            "AND length(trim(request_id)) > 0) OR "
            "(role = 'answer' AND parent_id IS NOT NULL AND request_id IS NULL)",
            name="ck_qa_role_fields",
        ),
        CheckConstraint("length(trim(text)) > 0", name="ck_qa_text"),
        CheckConstraint(
            "page IS NULL OR (typeof(page) = 'integer' AND page >= 0)", name="ck_qa_page"
        ),
        CheckConstraint("json_valid(data)", name="ck_qa_data"),
        Index("ix_qa_paper_created", "paper_id", "created_at", "id"),
        Index("ix_qa_thread_created", "thread_id", "created_at", "id"),
    )
