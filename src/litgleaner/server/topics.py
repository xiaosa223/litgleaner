"""课题：新建、列表、阅读路线和调研接口。"""

from typing import Annotated, cast
from urllib.parse import unquote

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from litgleaner.application.reading_route import ReadingRoute, reading_route
from litgleaner.application.survey import (
    SurveyStatus,
    get_preview,
    preview,
    queue,
    retry_waiting,
    status,
)
from litgleaner.application.survey_active import ActiveSurvey, active_surveys
from litgleaner.application.survey_plan import require_topic
from litgleaner.application.survey_results import goal_coverage
from litgleaner.application.survey_venues import VenueSummary
from litgleaner.application.topic_profile import ProfileGuess, infer_profile
from litgleaner.application.topic_setup import MAX_GOALS, MAX_NAME, TopicSummary, topic_summaries
from litgleaner.application.topic_venues import topic_venues
from litgleaner.domain.errors import ConfigError, InvalidRequest
from litgleaner.domain.survey import SurveyPreview, SurveyRound
from litgleaner.ports.topic_settings import TopicFields, TopicSettings
from litgleaner.server.runtime import Context, reloaded_topic_context
from litgleaner.server.security import DOCUMENT_PATH
from litgleaner.server.topic_drafts import install_topic_draft_routes
from litgleaner.server.topic_maps import install_topic_map_routes
from litgleaner.server.topic_settings import install_topic_settings_routes


class ConfirmSurvey(BaseModel):
    model_config = ConfigDict(extra="forbid")
    plan_id: str = Field(min_length=1, max_length=200)


class PreviewSurvey(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


_EMPTY_PREVIEW = PreviewSurvey()
_Text = Annotated[str, StringConstraints(max_length=8000)]


class NewTopic(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=MAX_NAME)
    background: _Text
    content: _Text
    goals: list[Annotated[str, StringConstraints(max_length=1000)]] = Field(
        min_length=1, max_length=MAX_GOALS
    )

    def fields(self) -> TopicFields:
        return TopicFields(self.name, self.background, self.content, tuple(self.goals))


class CreatedTopic(BaseModel):
    id: str


def _topic_settings(request: Request) -> TopicSettings:
    settings = cast(TopicSettings | None, request.app.state.topic_settings)
    if settings is None:
        raise InvalidRequest("topic_settings_unavailable")
    return settings


def _install_document_route(app: FastAPI) -> None:
    @app.post(DOCUMENT_PATH)
    async def profile_from_document(ctx: Context, request: Request) -> ProfileGuess:
        """上传任务书等文档，推断研究画像供新建课题表单预填；不写文件、不启用（ADR 0012）。"""
        name = unquote(request.headers.get("x-file-name", ""))[:255] or "document"
        content = await request.body()
        return await run_in_threadpool(infer_profile, ctx, name, content)


def _install_active_route(app: FastAPI) -> None:
    @app.get("/api/surveys/active")
    def surveys_active(ctx: Context) -> tuple[ActiveSurvey, ...]:
        """首页“课题调研”用：哪些课题有进行中的调研，进度再按运行编号查。"""
        return active_surveys(ctx)


def _install_retry_route(app: FastAPI) -> None:
    @app.post("/api/topics/{topic_id}/survey/runs/{run_id}/retry-waiting")
    def survey_retry_waiting(ctx: Context, topic_id: str, run_id: str) -> dict[str, int]:
        return {"retried": retry_waiting(ctx, topic_id, run_id)}


def _install_survey_results(app: FastAPI) -> None:
    @app.get("/api/topics/{topic_id}/survey/rounds")
    def survey_rounds(
        ctx: Context, topic_id: str, limit: int = Query(default=100, ge=1, le=1000)
    ) -> tuple[SurveyRound, ...]:
        require_topic(ctx, topic_id)
        return ctx.store.surveys.rounds(topic_id, limit=limit)

    @app.get("/api/topics/{topic_id}/survey/venues")
    def survey_venues(ctx: Context, topic_id: str) -> VenueSummary:
        return topic_venues(ctx, topic_id)

    @app.get("/api/topics/{topic_id}/survey/goals")
    def survey_goals(ctx: Context, topic_id: str) -> dict[str, int]:
        return goal_coverage(ctx, require_topic(ctx, topic_id))


def install_topic_routes(app: FastAPI) -> None:
    _install_document_route(app)
    _install_active_route(app)
    _install_retry_route(app)
    _install_survey_results(app)
    install_topic_map_routes(app)
    install_topic_draft_routes(app)
    install_topic_settings_routes(app)

    @app.get("/api/topics")
    def topics(request: Request) -> tuple[TopicSummary, ...]:
        return topic_summaries(reloaded_topic_context(request))

    @app.post("/api/topics")
    def create_topic(request: Request, body: NewTopic) -> CreatedTopic:
        try:
            return CreatedTopic(id=_topic_settings(request).create(body.fields()).id)
        except ConfigError:  # 写文件失败是服务端的问题；通用处理器的文案是模型设置的
            raise HTTPException(500, "topic_save_failed") from None

    @app.get("/api/topics/{topic_id}/reading-route")
    def route(
        ctx: Context, topic_id: str, limit_per_group: int = Query(default=10, ge=1, le=100)
    ) -> ReadingRoute:
        return reading_route(ctx, topic_id, limit_per_group=limit_per_group)

    @app.post("/api/topics/{topic_id}/survey/preview")
    def survey_preview(
        ctx: Context, topic_id: str, body: PreviewSurvey = _EMPTY_PREVIEW
    ) -> SurveyPreview:
        return preview(ctx, topic_id)

    @app.get("/api/topics/{topic_id}/survey/plans/{plan_id}")
    def survey_plan(ctx: Context, topic_id: str, plan_id: str) -> SurveyPreview:
        return get_preview(ctx, topic_id, plan_id)

    @app.post("/api/topics/{topic_id}/survey")
    def survey_confirm(ctx: Context, topic_id: str, body: ConfirmSurvey) -> SurveyStatus:
        return queue(ctx, topic_id, body.plan_id)

    @app.get("/api/topics/{topic_id}/survey/runs/{run_id}")
    def survey_status(ctx: Context, topic_id: str, run_id: str) -> SurveyStatus:
        return status(ctx, topic_id, run_id)
