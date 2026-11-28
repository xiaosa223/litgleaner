"""每个 HTTP 请求固定一个运行时快照，包含整个 SSE 生命周期。"""

from collections.abc import Callable
from typing import Annotated, cast

from fastapi import Depends, Request

from litgleaner.application.context import AppContext
from litgleaner.application.library_sync import with_current_library
from litgleaner.ports.topic_settings import TopicSettings


def request_context(request: Request) -> AppContext:
    provider = cast(Callable[[], AppContext], request.app.state.context_provider)
    return with_current_library(provider())


def reloaded_topic_context(request: Request) -> AppContext:
    if (settings := cast(TopicSettings | None, request.app.state.topic_settings)) is not None:
        settings.reload_topics()
    return request_context(request)


Context = Annotated[AppContext, Depends(request_context)]
