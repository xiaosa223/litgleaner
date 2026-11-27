from litgleaner.domain.preferences import (
    JSONValue,
    validate_preference,
    validate_preference_key,
)
from litgleaner.ports.store import Store


def all_preferences(store: Store) -> dict[str, JSONValue]:
    return store.preferences.all()


def put(store: Store, key: str, value: JSONValue, now: str) -> None:
    with store.atomic():
        validate_preference(key, value, store.preferences.all())
        store.preferences.put(key, value, now)


def delete(store: Store, key: str) -> None:
    validate_preference_key(key)
    store.preferences.delete(key)
