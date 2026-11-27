from sqlalchemy import CheckConstraint, Column, MetaData, Table, Text


def define_preferences(metadata: MetaData) -> Table:
    return Table(
        "ui_preference",
        metadata,
        Column("key", Text, primary_key=True),
        Column("value", Text, nullable=False),
        Column("updated_at", Text, nullable=False),
        CheckConstraint("json_valid(value)", name="ck_ui_preference_value"),
    )
