"""Store review recalls as answer cards and reuse the evaluation pipeline.

Revision ID: 0032
Revises: 0031
"""

import sqlalchemy as sa
from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None


def _immutable() -> None:
    for event in ("UPDATE", "DELETE"):
        op.get_bind().exec_driver_sql(
            f"CREATE TRIGGER answer_card_no_{event.lower()} BEFORE {event} ON answer_card "
            "BEGIN SELECT RAISE(ABORT, 'answer_card_immutable'); END"
        )


def _drop_triggers() -> None:
    for event in ("update", "delete"):
        op.get_bind().exec_driver_sql(f"DROP TRIGGER answer_card_no_{event}")


def upgrade() -> None:
    _drop_triggers()
    with op.batch_alter_table("answer_card") as batch:
        batch.alter_column("explanation_id", existing_type=sa.String(), nullable=True)
        batch.add_column(sa.Column("concept_id", sa.String(), nullable=True))
        batch.add_column(sa.Column("review_key", sa.String(), nullable=True))
        batch.add_column(sa.Column("review_question", sa.Text(), nullable=True))
        batch.create_foreign_key("fk_answer_card_concept", "concept", ["concept_id"], ["id"])
        batch.create_unique_constraint(
            "uq_answer_card_review", ["concept_id", "review_key", "revision"]
        )
        batch.create_check_constraint(
            "ck_answer_card_origin",
            "(explanation_id IS NOT NULL AND concept_id IS NULL AND review_key IS NULL "
            "AND review_question IS NULL) OR (explanation_id IS NULL AND concept_id IS NOT NULL "
            "AND review_key IS NOT NULL AND review_question IS NOT NULL "
            "AND json_valid(review_question))",
        )
    _immutable()


def downgrade() -> None:
    count = op.get_bind().execute(
        sa.text("SELECT count(*) FROM answer_card WHERE concept_id IS NOT NULL")
    )
    if count.scalar_one():
        raise RuntimeError("已有复习回忆，降级会丢失用户回答；请先备份并处理这些记录")
    _drop_triggers()
    with op.batch_alter_table("answer_card") as batch:
        batch.drop_constraint("ck_answer_card_origin", type_="check")
        batch.drop_constraint("uq_answer_card_review", type_="unique")
        batch.drop_constraint("fk_answer_card_concept", type_="foreignkey")
        for column in ("review_question", "review_key", "concept_id"):
            batch.drop_column(column)
        batch.alter_column("explanation_id", existing_type=sa.String(), nullable=False)
    _immutable()
