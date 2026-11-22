from alembic import op
from sqlalchemy import (
    JSON,
    REAL,
    Boolean,
    CheckConstraint,
    Column,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    String,
    Text,
    UniqueConstraint,
    false,
    text,
)

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None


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


def _canvas() -> None:
    op.create_table(
        "canvas",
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
    )
    op.create_index("ix_canvas_topic_updated", "canvas", ["topic_id", "updated_at"])


def _node() -> None:
    op.create_table(
        "canvas_node",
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
    )
    op.create_index(
        "uq_canvas_active_paper",
        "canvas_node",
        ["canvas_id", "paper_id"],
        unique=True,
        sqlite_where=text("kind = 'paper' AND deleted_at IS NULL"),
    )


def _edge() -> None:
    op.create_table(
        "canvas_edge",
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
    )
    op.create_index(
        "uq_canvas_active_edge",
        "canvas_edge",
        ["canvas_id", "source_id", "target_id"],
        unique=True,
        sqlite_where=text("deleted_at IS NULL"),
    )
    op.create_index("ix_canvas_edge_deleted_with", "canvas_edge", ["canvas_id", "deleted_with"])


def upgrade() -> None:
    _canvas()
    _node()
    _edge()
    op.create_table(
        "canvas_note_revision",
        Column("id", String, primary_key=True),
        Column("node_id", String, ForeignKey("canvas_node.id"), nullable=False),
        Column("text", Text, nullable=False),
        Column("tag", String, nullable=False),
        Column("created_at", String, nullable=False),
        CheckConstraint(_NOTE_TAGS, name="ck_canvas_note_revision_tag"),
    )
    op.create_index(
        "ix_canvas_note_revision_node", "canvas_note_revision", ["node_id", "created_at"]
    )
    for action in ("UPDATE", "DELETE"):
        op.execute(
            f"CREATE TRIGGER canvas_note_revision_no_{action.lower()} "
            f"BEFORE {action} ON canvas_note_revision FOR EACH ROW "
            "BEGIN SELECT RAISE(ABORT, 'canvas_note_revision is append-only'); END"
        )
    op.execute(
        "CREATE TRIGGER canvas_note_revision_no_replace BEFORE INSERT ON canvas_note_revision "
        "FOR EACH ROW WHEN EXISTS (SELECT 1 FROM canvas_note_revision WHERE id = NEW.id) "
        "BEGIN SELECT RAISE(ABORT, 'canvas_note_revision is append-only'); END"
    )


def downgrade() -> None:
    for table in ("canvas_note_revision", "canvas_edge", "canvas_node", "canvas"):
        op.drop_table(table)
