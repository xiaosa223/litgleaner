"""Subscription inference through the streaming Responses API."""

import re
from collections.abc import Callable, Generator, Iterator, Mapping
from contextlib import closing
from typing import Any

import httpx

from litgleaner.adapters.common.http import HttpClient, retry_after_seconds
from litgleaner.adapters.common.options import parse_options
from litgleaner.adapters.llm.base import LLMOptions, StreamState
from litgleaner.adapters.llm.catalog import read_catalog
from litgleaner.adapters.llm.openai import DEFAULT_BASE_URL, OpenAIResponsesLLM
from litgleaner.adapters.llm.structured import complete_stream
from litgleaner.domain.errors import (
    AuthFailed,
    ConfigError,
    InvalidRequest,
    RateLimited,
    SchemaChanged,
    TransientError,
)
from litgleaner.ports.llm import (
    LLMRequest,
    LLMResponse,
    ModelInfo,
    StreamEvent,
    StructuredDone,
    StructuredEvent,
    TextRequest,
)
from litgleaner.ports.model_settings import USER_INITIATED_TASKS

_QUOTA_CODES = {
    "subscription_sharing_usage_limit_exceeded",
    "subscription_sharing_usage_unavailable",
}
_AUTH_CODES = {"invalid_token", "token_expired", "invalid_api_key"}


def _error_code(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    error = payload.get("error", payload)
    code = error.get("code") if isinstance(error, dict) else None
    return code if isinstance(code, str) else None


class _SubscriptionHttp(HttpClient):
    def _raise_for_status(self, response: httpx.Response) -> None:
        status = response.status_code
        if response.is_success:
            return
        try:
            code = _error_code(response.json())
        except ValueError:
            code = None
        if status == 429 or code in _QUOTA_CODES:
            raise RateLimited(
                "subscription_quota_exceeded",
                retry_after_seconds=retry_after_seconds(response.headers.get("Retry-After")),
            )
        if status in {401, 403} or code in _AUTH_CODES:
            raise AuthFailed("subscription_token_invalid")
        if status in {400, 422}:
            raise SchemaChanged("subscription_request_rejected")
        raise TransientError("subscription_response_unavailable")


class _SubscriptionResponses(OpenAIResponsesLLM):
    http_client = _SubscriptionHttp
    follow_redirects = False

    def _body(
        self, request: LLMRequest, system: str, schema: dict[str, Any] | None
    ) -> dict[str, Any]:
        body = super()._body(request, system, schema)
        body["input"] = [{"role": "user", "content": request.user}]
        return body

    def _set_output_limit(self, body: dict[str, Any], field: str, value: int) -> None:
        return None

    def _request_body(self, body: dict[str, Any], effort: str | None) -> dict[str, Any]:
        return body

    def _stream_event(self, event: str | None, data: Any, state: StreamState) -> str | None:
        kind = data.get("type", event)
        if kind in {"error", "response.failed"}:
            payload = data["response"] if kind == "response.failed" else data
            if kind == "response.failed":
                super()._finish({**payload, "status": None}, state)
            self._response_error(payload)
        if kind == "response.refusal.delta":
            state.stop, state.detail = "refused", "subscription_response_refused"
            return None
        if kind in {"response.completed", "response.incomplete"}:
            state.finished = True
        return super()._stream_event(event, data, state)

    def _response_error(self, payload: Any) -> None:
        code = _error_code(payload)
        if code in _QUOTA_CODES:
            raise RateLimited("subscription_quota_exceeded", retry_after_seconds=900)
        if code in _AUTH_CODES:
            raise AuthFailed("subscription_token_invalid")
        raise TransientError("subscription_response_failed")

    def _check_stop(self, state: StreamState) -> None:
        super()._check_stop(state)
        if not state.finished:
            raise TransientError("subscription_stream_incomplete")

    def list_models(self) -> tuple[ModelInfo, ...]:
        def visible(path: str, params: Mapping[str, Any] | None) -> Any:
            payload = self._http.get_json(path, params)
            if not isinstance(payload, dict) or not isinstance(payload.get("data"), list):
                raise SchemaChanged("subscription_models_invalid")
            return {
                "data": [
                    {key: item[key] for key in ("id", "supported_reasoning_levels") if key in item}
                    for item in payload["data"]
                    if isinstance(item, dict) and item.get("visibility") == "list"
                ]
            }

        return read_catalog("openai_responses", visible)


class ChatGPTPlanLLM:
    protocol = "openai_chatgpt_plan"

    def __init__(
        self,
        name: str,
        options: Mapping[str, Any],
        access_token: Callable[[], str],
        reserve_call: Callable[[int], None],
        *,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        safe_options = {
            key: options[key]
            for key in ("base_url", "structured", "timeout_seconds")
            if key in options
        }
        parsed = parse_options(LLMOptions, safe_options, name)
        try:
            base_url = httpx.URL(parsed.base_url or DEFAULT_BASE_URL)
        except httpx.InvalidURL:
            raise ConfigError("subscription_endpoint_invalid") from None
        secure = base_url.scheme == "https"
        loopback = base_url.scheme == "http" and base_url.host == "127.0.0.1"
        if (
            not (secure or loopback)
            or not base_url.host
            or base_url.userinfo
            or base_url.query
            or base_url.fragment
        ):
            raise ConfigError("subscription_endpoint_invalid")
        limit = options.get("max_calls_per_day")
        if limit is not None and (type(limit) is not int or limit < 0):
            raise ConfigError("subscription_call_limit_invalid")
        self._name, self._options, self._limit = name, safe_options, limit
        self._access_token, self._reserve_call, self._transport = (
            access_token,
            reserve_call,
            transport,
        )

    def _client(self, task: str | None = None) -> _SubscriptionResponses:
        if task is not None and task not in (*USER_INITIATED_TASKS, "configuration_test"):
            raise InvalidRequest("subscription_background_task_unsupported")
        token = self._access_token()
        if not re.fullmatch(r"[\x21-\x7e]+", token):
            raise AuthFailed("subscription_token_invalid")
        if task is not None and self._limit is not None:
            self._reserve_call(self._limit)
        return _SubscriptionResponses(self._name, self._options, token, transport=self._transport)

    def complete(self, request: LLMRequest) -> LLMResponse:
        with closing(self.complete_stream(request)) as events:
            for event in events:
                if isinstance(event, StructuredDone):
                    if event.error is not None:
                        raise event.error
                    if event.response is not None:
                        return event.response
        raise TransientError("subscription_stream_incomplete")

    def complete_stream(self, request: LLMRequest) -> Generator[StructuredEvent]:
        with closing(self._client(request.task)) as client:
            yield from complete_stream(client, request)

    def stream(self, request: TextRequest) -> Iterator[StreamEvent]:
        with closing(self._client(request.task)) as client:
            yield from client.stream(request)

    def list_models(self) -> tuple[ModelInfo, ...]:
        with closing(self._client()) as client:
            return client.list_models()

    def price(self, model: str) -> None:
        return None

    def close(self) -> None:
        return None
