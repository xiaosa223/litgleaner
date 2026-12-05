from alembic import op
from sqlalchemy import Column, String

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("job", Column("pending_outcome", String))


def downgrade() -> None:
    op.drop_column("job", "pending_outcome")
