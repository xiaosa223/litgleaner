from typing import cast

from fastapi import FastAPI, Request
from pydantic import Field

from litgleaner.domain.errors import InvalidRequest
from litgleaner.infra.config import FavoriteModel, ReasoningEffort
from litgleaner.ports.answerers import (
    ANSWERER_MODEL_PATTERN,
    Answerers,
    AnswerersView,
    FavoriteRef,
)
from litgleaner.server.schemas import _Body


class AnswererBody(_Body):
    source: str = Field(min_length=1, max_length=80)
    model: str | None = Field(
        default=None, min_length=1, max_length=200, pattern=ANSWERER_MODEL_PATTERN
    )
    effort: ReasoningEffort | None = None


class FavoritesBody(_Body):
    favorites: tuple[FavoriteModel, ...] = Field(max_length=50)


def _settings(request: Request) -> Answerers:
    settings = request.app.state.model_settings
    if settings is None or not hasattr(settings, "answerers_view"):
        raise InvalidRequest("model_settings_unavailable")
    return cast(Answerers, settings)


def install_answerer_routes(app: FastAPI) -> None:
    @app.get("/api/answerers")
    def answerers(request: Request, refresh: bool = False) -> AnswerersView:
        return _settings(request).answerers_view(refresh=refresh)

    @app.put("/api/answerers/current")
    def select(request: Request, body: AnswererBody) -> AnswerersView:
        return _settings(request).select_answerer(body.source, body.model, body.effort)

    @app.put("/api/answerers/favorites")
    def favorites(request: Request, body: FavoritesBody) -> AnswerersView:
        return _settings(request).save_favorites(
            tuple(FavoriteRef(item.source, item.model) for item in body.favorites)
        )
