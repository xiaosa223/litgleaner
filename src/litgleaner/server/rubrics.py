from typing import Annotated, cast

from fastapi import Depends, FastAPI, Request

from litgleaner.application import rubric_preview, rubric_settings, venue_sync
from litgleaner.application.venue_board import VenueSyncSummary
from litgleaner.application.venue_sync import VenueSyncStatus
from litgleaner.domain.base import FrozenModel
from litgleaner.domain.errors import InvalidRequest
from litgleaner.ports.rubric_settings import (
    RubricCatalogView,
    RubricSettings,
    RubricUpdateBody,
    SavedTopicRubric,
    TopicRubricView,
    VenueCatalogView,
    VenueImportBody,
    VenueImportResult,
)
from litgleaner.server.runtime import Context


class ReassessResult(FrozenModel):
    queued: int


def _settings(request: Request) -> RubricSettings:
    settings = cast(RubricSettings | None, request.app.state.rubric_settings)
    if settings is None:
        raise InvalidRequest("当前服务未启用评分准则与期刊目录写入")
    return settings


Settings = Annotated[RubricSettings, Depends(_settings)]


def _venue_sync_routes(app: FastAPI) -> None:
    @app.get("/api/venues/sync")
    def venue_sync_status(ctx: Context) -> VenueSyncStatus:
        return venue_sync.status(ctx)

    @app.post("/api/venues/sync")
    def venue_sync_now(ctx: Context) -> VenueSyncSummary:
        return venue_sync.sync(ctx)


def install_rubric_routes(app: FastAPI) -> None:
    _venue_sync_routes(app)

    @app.get("/api/rubrics/catalog")
    def catalog(ctx: Context) -> RubricCatalogView:
        return rubric_settings.catalog(ctx)

    @app.get("/api/topics/{topic_id}/rubric")
    def topic_rubric(ctx: Context, topic_id: str) -> TopicRubricView:
        return rubric_settings.view(ctx, topic_id)

    @app.post("/api/topics/{topic_id}/rubric/preview")
    def preview_rubric(
        ctx: Context, topic_id: str, body: RubricUpdateBody
    ) -> rubric_preview.RankingPreview:
        return rubric_preview.preview(ctx, topic_id, body)

    @app.put("/api/topics/{topic_id}/rubric")
    def save_rubric(settings: Settings, topic_id: str, body: RubricUpdateBody) -> SavedTopicRubric:
        return settings.save_rubric(topic_id, body)

    @app.post("/api/topics/{topic_id}/rubric/reassess")
    def reassess(ctx: Context, topic_id: str) -> ReassessResult:
        return ReassessResult(queued=rubric_settings.queue_reassessment(ctx, topic_id))

    @app.get("/api/settings/venues")
    def venue_catalog(ctx: Context) -> VenueCatalogView:
        return rubric_settings.venues(ctx)

    @app.post("/api/settings/venues/import")
    def import_venues(settings: Settings, body: VenueImportBody) -> VenueImportResult:
        return settings.import_venues(body)
