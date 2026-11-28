from typing import Any

from fastapi import FastAPI
from pydantic import Field

from litgleaner.application import audit
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import RequestBody


class MissBody(RequestBody):
    identifier: str = Field(min_length=1, max_length=500)


def install_audit_routes(app: FastAPI) -> None:
    @app.get("/api/topics/{topic_id}/audit")
    def topic_audit(ctx: Context, topic_id: str) -> dict[str, Any]:
        logs = [
            {key: value for key, value in row.items() if key != "topic_id"}
            for row in ctx.store.audit.miss_logs(topic_id)
        ]
        return {
            "topic_id": topic_id,
            "coverage": audit.audit_coverage(ctx, topic_id),
            "gate_drops": audit.audit_gate_drops(ctx, topic_id),
            "miss_logs": logs,
        }

    @app.post("/api/topics/{topic_id}/audit/miss")
    def miss(ctx: Context, topic_id: str, body: MissBody) -> dict[str, Any]:
        result = audit.audit_miss(ctx, topic_id, body.identifier)
        result.pop("miss_logs")
        return result
