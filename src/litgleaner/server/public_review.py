from typing import Any

from fastapi import FastAPI

from litgleaner.application import public_review
from litgleaner.server.runtime import Context


def install_public_review_routes(app: FastAPI) -> None:
    @app.get("/api/public-reviews")
    def reviews(ctx: Context, status: str = "pending") -> list[dict[str, Any]]:
        return public_review.list_reviews(ctx, status)

    @app.post("/api/public-reviews/{review_id}/approve")
    def approve(ctx: Context, review_id: str) -> dict[str, Any]:
        return public_review.decide(ctx, review_id, True)

    @app.post("/api/public-reviews/{review_id}/reject")
    def reject(ctx: Context, review_id: str) -> dict[str, Any]:
        return public_review.decide(ctx, review_id, False)
