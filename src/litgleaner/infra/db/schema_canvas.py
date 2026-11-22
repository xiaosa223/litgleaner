from sqlalchemy import (
    JSON,
    REAL,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    false,
    text,
)

_NOTE_TAGS = "tag IN ('idea', 'question', 'gap', 'conclusion')"
_NODE_KIND = """
CASE kind
    WHEN 'paper' THEN paper_id IS NOT NULL
    WHEN 'excerpt' THEN paper_id IS NOT NULL AND quote IS NOT NULL
        AND length(quote) BETWEEN 1 AND 2000 AND excerpt_source IS NOT NULL
        AND excerpt_source IN ('abstract', 'fulltext')
        AND (excerpt_source = 'abstract' OR page IS NOT NULL)
    WHEN 'note' THEN text IS NOT NULL AND length(text) <= 4000
        AND tag IS NOT NULL AND tag IN ('idea', 'question', 'gap', 'conclusion')
    WHEN 'frame' THEN name IS NOT NULL AND length(name) BETWEEN 1 AND 60
        AND w IS NOT NULL AND h IS NOT NULL AND w >= 40 AND h >= 40
    ELSE 0
END
"""
_NODE_SIZE = """
(w IS NULL OR (w > 0 AND w <= 100000))
AND (h IS NULL OR (h > 0 AND h <= 100000))
"""
_BBOX = """
CASE WHEN bbox IS NULL THEN 1 WHEN json_valid(bbox) THEN
    json_type(bbox) = 'array' AND json_array_length(bbox) = 4
    AND json_type(bbox, '$[0]') = 'integer' AND json_extract(bbox, '$[0]') BETWEEN 0 AND 1000
    AND json_type(bbox, '$[1]') = 'integer' AND json_extract(bbox, '$[1]') BETWEEN 0 AND 1000
    AND json_type(bbox, '$[2]') = 'integer' AND json_extract(bbox, '$[2]') BETWEEN 0 AND 1000
    AND json_type(bbox, '$[3]') = 'integer' AND json_extract(bbox, '$[3]') BETWEEN 0 AND 1000
ELSE 0 END
"""


def _canvas(metadata: MetaData) -> Table:
    return Table(
        "canvas",
        metadata,
        Column("id", String, primary_key=True),
        Column("topic_id", String, nullable=False),
        Column("question", Text, nullable=False),
        Column("goal_ids", JSON(none_as_null=True), nullable=False),
        Column("created_at", String, nullable=False),
        Column("updated_at", String, nullable=False),
        Column("deleted_at", String),
        CheckConstraint("length(question) BETWEEN 1 AND 300", name="ck_canvas_question"),
        CheckConstraint(
            "CASE WHEN json_valid(goal_ids) THEN json_type(goal_ids) = 'array' "
            "AND json_array_length(goal_ids) <= 20 ELSE 0 END",
            name="ck_canvas_goal_ids",
        ),
        Index("ix_canvas_topic_updated", "topic_id", "updated_at"),
    )


def _node(metadata: MetaData) -> Table:
    return Table(
        "canvas_node",
        metadata,
        Column("id", String, primary_key=True),
        Column("canvas_id", String, ForeignKey("canvas.id"), nullable=False),
        Column("kind", String, nullable=False),
        Column("x", REAL, nullable=False),
        Column("y", REAL, nullable=False),
        Column("w", REAL),
        Column("h", REAL),
        Column("paper_id", String, ForeignKey("paper.id")),
        Column("label", Text),
        Column("quote", Text),
        Column("page", Integer),
        Column("bbox", JSON(none_as_null=True)),
        Column("excerpt_source", String),
        Column("text", Text),
        Column("tag", String),
        Column("resolved", Boolean, nullable=False, server_default=false()),
        Column("change_mind", Text),
        Column("decided_at", String),
        Column("name", Text),
        Column("created_at", String, nullable=False),
        Column("updated_at", String, nullable=False),
        Column("deleted_at", String),
        Column("deleted_with", String),
        UniqueConstraint("canvas_id", "id"),
        CheckConstraint(_NODE_KIND, name="ck_canvas_node_kind"),
        CheckConstraint(_BBOX, name="ck_canvas_node_bbox"),
        CheckConstraint(_NODE_SIZE, name="ck_canvas_node_size"),
        CheckConstraint(
            "x BETWEEN -1000000 AND 1000000 AND y BETWEEN -1000000 AND 1000000",
            name="ck_canvas_node_position",
        ),
        Index(
            "uq_canvas_active_paper",
            "canvas_id",
            "paper_id",
            unique=True,
            sqlite_where=text("kind = 'paper' AND deleted_at IS NULL"),
        ),
    )


def _edge(metadata: MetaData) -> Table:
    return Table(
        "canvas_edge",
        metadata,
        Column("id", String, primary_key=True),
        Column("canvas_id", String, ForeignKey("canvas.id"), nullable=False),
        Column("source_id", String, nullable=False),
        Column("target_id", String, nullable=False),
        Column("type", String, nullable=False),
        Column("reason", Text),
        Column("answered", Boolean, nullable=False, server_default=false()),
        Column("created_at", String, nullable=False),
        Column("updated_at", String, nullable=False),
        Column("deleted_at", String),
        Column("deleted_with", String),
        ForeignKeyConstraint(
            ["canvas_id", "source_id"], ["canvas_node.canvas_id", "canvas_node.id"]
        ),
        ForeignKeyConstraint(
            ["canvas_id", "target_id"], ["canvas_node.canvas_id", "canvas_node.id"]
        ),
        CheckConstraint(
            "type IN ('support', 'rebut', 'cause', 'premise', 'example', 'contrast', 'related')",
            name="ck_canvas_edge_type",
        ),
        CheckConstraint("source_id != target_id", name="ck_canvas_edge_endpoints"),
        CheckConstraint("answered = 0 OR type = 'rebut'", name="ck_canvas_edge_answered"),
        Index(
            "uq_canvas_active_edge",
            "canvas_id",
            "source_id",
            "target_id",
            unique=True,
            sqlite_where=text("deleted_at IS NULL"),
        ),
        Index("ix_canvas_edge_deleted_with", "canvas_id", "deleted_with"),
    )


def define_canvas(metadata: MetaData) -> tuple[Table, Table, Table, Table]:
    return (
        _canvas(metadata),
        _node(metadata),
        _edge(metadata),
        Table(
            "canvas_note_revision",
            metadata,
            Column("id", String, primary_key=True),
            Column("node_id", String, ForeignKey("canvas_node.id"), nullable=False),
            Column("text", Text, nullable=False),
            Column("tag", String, nullable=False),
            Column("created_at", String, nullable=False),
            CheckConstraint(_NOTE_TAGS, name="ck_canvas_note_revision_tag"),
            Index("ix_canvas_note_revision_node", "node_id", "created_at"),
        ),
    )
