from fastapi import FastAPI
from pydantic import JsonValue

from litgleaner.application import preferences
from litgleaner.domain.preferences import JSONValue
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import RequestBody


class PreferenceBody(RequestBody):
    value: JsonValue


def install_preference_routes(app: FastAPI) -> None:
    @app.get("/api/preferences")
    def all_preferences(ctx: Context) -> dict[str, JSONValue]:
        return preferences.all_preferences(ctx.store)

    @app.put("/api/preferences/{key}", status_code=204)
    def put(ctx: Context, key: str, body: PreferenceBody) -> None:
        preferences.put(ctx.store, key, body.value, ctx.now_iso())

    @app.delete("/api/preferences/{key}", status_code=204)
    def delete(ctx: Context, key: str) -> None:
        preferences.delete(ctx.store, key)
