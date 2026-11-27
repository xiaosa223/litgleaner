"""学术 API 共用的 HTTP 客户端：限速、错误分类、密钥脱敏、原始响应留档。

失败归类成统一的错误类型，重试和退避由任务调度负责。唯一例外是 HTTP 429：
等待时间短时在请求内按 Retry-After 等一下再试（ADR 0015），长的仍交给调度推迟。
"""

import json
import threading
import time
from collections.abc import Callable, Iterable, Iterator, Mapping
from email.utils import parsedate_to_datetime
from importlib.metadata import PackageNotFoundError, version
from typing import Any

import httpx

from litgleaner.adapters.common.capture import (
    capture_format,
    capture_http,
    capture_inputs,
    replay_input,
    scrub_response_text,
    scrub_text,
    secret_variants,
)
from litgleaner.domain.errors import (
    AuthFailed,
    RateLimited,
    SchemaChanged,
    TransientError,
)

DEFAULT_RETRY_SECONDS = 900
RATE_RETRIES = 2
MAX_RATE_WAIT_SECONDS = 30
_RATE_BACKOFF_SECONDS = 5
_MESSAGE_LIMIT = 200
_ERROR_STATUS = 400
_MISSING = frozenset({404, 410})


def _client_version() -> str:
    try:
        return version("litgleaner")
    except PackageNotFoundError:
        return "dev"


def user_agent(contact_email: str | None) -> str:
    """多数学术 API 要求客户端可识别，带上联系邮箱会进入更稳定的“礼貌通道”。"""
    contact = f"; mailto:{contact_email}" if contact_email else ""
    return f"litgleaner/{_client_version()} (literature monitor{contact})"


def _pause(seconds: float) -> None:
    time.sleep(seconds)


def _rate_wait(response: httpx.Response, attempt: int, now: float | None = None) -> float | None:
    if response.status_code != 429 or attempt >= RATE_RETRIES:
        return None
    header = response.headers.get("Retry-After") or response.headers.get("X-RateLimit-Retry-After")
    if not header:
        return float(_RATE_BACKOFF_SECONDS * (attempt + 1))
    seconds = retry_after_seconds(header, now)
    return float(seconds) if seconds <= MAX_RATE_WAIT_SECONDS else None


def retry_after_seconds(value: str | None, now: float | None = None) -> int:
    if not value:
        return DEFAULT_RETRY_SECONDS
    text = value.strip()
    if text.isascii() and text.isdecimal():
        return max(1, int(text))
    try:
        moment = parsedate_to_datetime(value).timestamp()
    except (TypeError, ValueError):
        return DEFAULT_RETRY_SECONDS
    return max(1, int(moment - (now if now is not None else time.time())))


class HttpClient:
    def __init__(
        self,
        service: str,
        *,
        base_url: str = "",
        contact_email: str | None = None,
        secrets: Iterable[str | None] = (),
        headers: Mapping[str, str] | None = None,
        min_interval: float = 0.0,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        keep_raw: bool = True,
        follow_redirects: bool = True,
    ) -> None:
        self.service = service
        # 全文来源不需要原始留档，关掉以免长时间运行时内存一直增长。
        replay = replay_input()
        self._keep_raw = keep_raw and replay is None
        self._replay_time = replay.timestamp if replay is not None else None
        plain = tuple(s for s in secrets if s)
        # URL 里的密钥是编码后的形式，也要一起脱敏。
        self._secrets = secret_variants(plain)
        self._origin = httpx.URL(base_url).host if base_url else None
        self._secret_headers = frozenset(
            name.lower()
            for name, value in (headers or {}).items()
            if any(secret in value for secret in plain)
        )
        self._client = httpx.Client(
            base_url=base_url,
            headers={"User-Agent": user_agent(contact_email), **(headers or {})},
            timeout=timeout,
            follow_redirects=follow_redirects,
            transport=httpx.MockTransport(replay.respond) if replay is not None else transport,
            trust_env=replay is None,
            event_hooks={
                "request": [self._drop_secrets_off_origin],
                "response": [self._capture_response],
            },
        )
        if replay is not None:
            replay.on_close(self.close)
        self._min_interval = min_interval if replay is None else 0
        self._monotonic = monotonic
        self._sleep = sleep
        self._last: float | None = None
        self._turn = threading.Lock()
        self._raw_local = threading.local()

    @property
    def _pages(self) -> list[bytes]:
        # 同一同步客户端会被 HTTP 请求和调度线程复用；只共享连接，不共享调用归档。
        pages: list[bytes] | None = getattr(self._raw_local, "pages", None)
        if pages is None:
            pages = []
            self._raw_local.pages = pages
        return pages

    def _drop_secrets_off_origin(self, request: httpx.Request) -> None:
        """重定向到其他主机时去掉带密钥的请求头（httpx 只会自动去掉 Authorization）。"""
        if self._origin is None or request.url.host == self._origin:
            return
        for name in self._secret_headers:
            request.headers.pop(name, None)

    def scrub(self, text: str) -> str:
        return scrub_text(text, self._secrets)

    @property
    def min_interval(self) -> float:
        return self._min_interval

    def _capture_response(self, response: httpx.Response) -> None:
        if self._keep_raw:
            capture_http(response, self.scrub, self._secrets)

    def _wait_turn(self) -> None:
        with self._turn:
            if self._last is not None and self._min_interval > 0:
                remaining = self._min_interval - (self._monotonic() - self._last)
                if remaining > 0:
                    self._sleep(remaining)
            self._last = self._monotonic()

    def _send(self, call: Callable[[], httpx.Response]) -> httpx.Response:
        attempt = 0
        while True:
            self._wait_turn()
            try:
                response = call()
            except httpx.HTTPError as error:
                raise TransientError(f"连接 {self.service} 失败：{type(error).__name__}") from error
            self._remember(response)
            wait = _rate_wait(response, attempt, self._replay_time)
            if wait is None:
                return response
            if self._replay_time is None:
                _pause(wait)
            attempt += 1

    def get(
        self,
        path: str,
        params: Mapping[str, Any] | None = None,
        *,
        headers: Mapping[str, str] | None = None,
        allow_missing: bool = False,
    ) -> httpx.Response | None:
        """返回成功的响应；allow_missing 时 404/410 返回 None。其余失败抛统一错误。"""
        response = self._send(lambda: self._client.get(path, params=params, headers=headers))
        if allow_missing and response.status_code in _MISSING:
            return None
        self._raise_for_status(response)
        return response

    def get_json(
        self,
        path: str,
        params: Mapping[str, Any] | None = None,
        *,
        headers: Mapping[str, str] | None = None,
        allow_missing: bool = False,
    ) -> Any:
        with capture_format("json"):
            response = self.get(path, params, headers=headers, allow_missing=allow_missing)
            if response is None:
                return None
            try:
                return response.json()
            except ValueError as error:
                raise SchemaChanged(f"{self.service} 返回的不是 JSON") from error

    def post_json(
        self, path: str, body: Mapping[str, Any], *, headers: Mapping[str, str] | None = None
    ) -> Any:
        """POST JSON 并解析 JSON 响应。错误分类与 get 相同。"""
        with capture_format("json"):
            response = self._send(lambda: self._client.post(path, json=body, headers=headers))
            self._raise_for_status(response)
            try:
                return response.json()
            except ValueError as error:
                raise SchemaChanged(f"{self.service} 返回的不是 JSON") from error

    def post_lines(
        self,
        path: str,
        body: Mapping[str, Any],
        *,
        params: Mapping[str, str] | None = None,
    ) -> Iterator[str]:
        """POST JSON，逐行读取流式响应（SSE）。

        错误分类与 post_json 相同；读到一半断开算临时错误。
        """
        self._wait_turn()
        try:
            request = self._client.build_request("POST", path, json=body, params=params)
            # 留档钩子只在收到响应头时触发；停用留档只包住发送，不跨 yield 持有上下文令牌。
            # 服务端在线程池里逐次 next() 流式生成器，每次都在新的上下文副本里执行。
            with capture_inputs(None):
                response = self._client.send(request, stream=True)
            try:
                if response.status_code >= _ERROR_STATUS:
                    response.read()
                    self._raise_for_status(response)
                yield from response.iter_lines()
            finally:
                response.close()
        except httpx.HTTPError as error:
            raise TransientError(f"{self.service} 连接中断：{type(error).__name__}") from error

    def get_text(
        self, path: str, params: Mapping[str, Any] | None = None, *, allow_missing: bool = False
    ) -> str | None:
        with capture_format("text"):
            response = self.get(path, params, allow_missing=allow_missing)
            return None if response is None else response.text

    def raw_log(self) -> bytes:
        """当前线程本次调用收到的所有页面，每行一个 JSON，供发现阶段留档重放。"""
        return b"\n".join(self._pages)

    def reset_raw_log(self) -> None:
        self._raw_local.pages = []

    def close(self) -> None:
        self._client.close()

    def _remember(self, response: httpx.Response) -> None:
        if not self._keep_raw:
            return
        entry = {
            "url": self.scrub(str(response.request.url)),
            "status": response.status_code,
            "body": scrub_response_text(response, self._secrets),
        }
        self._pages.append(json.dumps(entry, ensure_ascii=False).encode("utf-8"))

    def _raise_for_status(self, response: httpx.Response) -> None:
        status = response.status_code
        if status < 400:
            return
        detail = (
            scrub_response_text(response, self._secrets).strip().replace("\n", " ")[:_MESSAGE_LIMIT]
        )
        text = f"{self.service} 返回 HTTP {status}：{detail}"
        if status in {401, 403}:
            raise AuthFailed(f"{text}。请检查 API key 或访问权限")
        if status == 429:
            header = response.headers.get("Retry-After") or response.headers.get(
                "X-RateLimit-Retry-After"
            )
            raise RateLimited(
                text, retry_after_seconds=retry_after_seconds(header, self._replay_time)
            )
        if status in {400, 422}:
            raise SchemaChanged(f"{text}（请求不被接受，适配器可能需要修改）")
        raise TransientError(text)
