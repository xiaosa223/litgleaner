import json
from typing import cast

from sqlalchemy import select
from sqlalchemy.dialects.sqlite import insert

from litgleaner.domain.preferences import JSONValue, serialize_preference_value
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import ui_preference


class SqlPreferenceRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def all(self) -> dict[str, JSONValue]:
        return {
            row.key: cast(JSONValue, json.loads(row.value))
            for row in self._db.fetch(select(ui_preference))
        }

    def put(self, key: str, value: JSONValue, now: str) -> None:
        statement = insert(ui_preference).values(
            key=key, value=serialize_preference_value(value), updated_at=now
        )
        self._db.write(
            statement.on_conflict_do_update(
                index_elements=[ui_preference.c.key],
                set_={"value": statement.excluded.value, "updated_at": now},
            )
        )

    def delete(self, key: str) -> None:
        self._db.write(ui_preference.delete().where(ui_preference.c.key == key))
