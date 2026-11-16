from alembic import op
from sqlalchemy import Column, String

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("job", Column("wait_source", String, nullable=True))


def downgrade() -> None:
    op.drop_column("job", "wait_source")
