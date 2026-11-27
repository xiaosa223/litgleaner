from alembic import op
from sqlalchemy import CheckConstraint, Column, Text

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "ui_preference",
        Column("key", Text, primary_key=True),
        Column("value", Text, nullable=False),
        Column("updated_at", Text, nullable=False),
        CheckConstraint("json_valid(value)", name="ck_ui_preference_value"),
    )


def downgrade() -> None:
    op.drop_table("ui_preference")
