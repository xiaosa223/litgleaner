"""Serve the exact recorded input sequence to a production source parser."""

import hashlib
import json
from base64 import b64decode
from collections.abc import Callable, Sequence
from contextlib import ExitStack
from datetime import UTC, datetime
from typing import Any, Literal

import httpx
import zstandard
from pydantic import BaseModel, ConfigDict, Field

from litgleaner.adapters.common.capture import (
    _encoding,
    _Rows,
    _scrub_bytes,
    _sql_value,
    scrub_text,
    secret_variants,
)
from litgleaner.ports.blobstore import BlobStore
from litgleaner.ports.source_capture import CaptureAttempt, CapturedInput, ReplayMismatch

__all__ = ["OFFLINE_CREDENTIAL", "RecordedInputs", "ReplayMismatch", "verify_inputs"]

OFFLINE_CREDENTIAL = "litgleaner-offline-placeholder.invalid"
_SECRET_FORMS = secret_variants((OFFLINE_CREDENTIAL,))


class _HttpEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1] = Field(alias="schema")
    method: str
    url: str
    request_body: str
    status: int = Field(ge=100, le=599)
    headers: dict[str, str]
    body: str
    complete: bool
    body_encoding: str


class _SqlEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1] = Field(alias="schema")
    sql: str
    parameters: list[Any]
    rows: list[list[Any]]


def _sqlite_value(value: Any) -> str | int | float | bytes | None:
    if value is None or (isinstance(value, str | int | float) and not isinstance(value, bool)):
        return value
    if isinstance(value, dict) and value.keys() == {"type", "base64"} and value["type"] == "bytes":
        return b64decode(value["base64"], validate=True)
    raise ReplayMismatch("录制的 SQLite 值无效")


def verify_inputs(
    attempt: CaptureAttempt, items: tuple[CapturedInput, ...], blobs: BlobStore
) -> tuple[tuple[str, bytes], ...]:
    if not items:
        raise ReplayMismatch("缺少录制输入")
    verified = []
    for index, item in enumerate(items):
        if item.position != index or item.attempt_id != attempt.id:
            raise ReplayMismatch("录制输入索引不连续或归属不匹配")
        try:
            compressed = blobs.get(item.blob_key)
            if zstandard.frame_content_size(compressed) != item.size:
                raise ReplayMismatch(f"位置 {item.position} 的输入字节数不匹配")
            raw = zstandard.ZstdDecompressor().decompress(compressed, allow_extra_data=False)
        except (OSError, zstandard.ZstdError) as error:
            raise ReplayMismatch(f"位置 {item.position} 的输入不存在或无法解压") from error
        if len(raw) != item.size or hashlib.sha256(raw).hexdigest() != item.sha256:
            raise ReplayMismatch(f"位置 {item.position} 的输入摘要或字节数不匹配")
        verified.append((item.kind, raw))
    return tuple(verified)


class RecordedInputs:
    def __init__(
        self,
        attempt: CaptureAttempt,
        inputs: tuple[tuple[str, bytes], ...],
        resources: ExitStack,
    ) -> None:
        started = datetime.fromisoformat(attempt.started_at)
        self.timestamp = (started if started.tzinfo else started.replace(tzinfo=UTC)).timestamp()
        self._inputs = inputs
        self._resources = resources
        self._position = 0

    def on_close(self, close: Callable[[], None]) -> None:
        self._resources.callback(close)

    def take(self, kind: str) -> bytes:
        if self._position >= len(self._inputs):
            raise ReplayMismatch(f"位置 {self._position} 缺少 {kind} 输入")
        recorded_kind, raw = self._inputs[self._position]
        if recorded_kind != kind:
            raise ReplayMismatch(f"位置 {self._position} 的输入类型与解析器请求不匹配")
        self._position += 1
        return raw

    def finish(self) -> None:
        if self._position != len(self._inputs):
            raise ReplayMismatch(f"位置 {self._position} 起仍有未消费的录制输入")

    def respond(self, request: httpx.Request) -> httpx.Response:
        raw = self.take("http")
        try:
            entry = _HttpEntry.model_validate_json(raw)
            body = b64decode(entry.body, validate=True)
            request_body = b64decode(entry.request_body, validate=True)
        except ValueError as error:
            raise ReplayMismatch("录制的 HTTP 输入结构无效") from error
        headers = entry.headers
        request_url = scrub_text(str(request.url), _SECRET_FORMS)
        scrubbed_body = _scrub_bytes(request.content, _SECRET_FORMS, _encoding(request.content))
        if (request.method, request_url, scrubbed_body) != (entry.method, entry.url, request_body):
            raise ReplayMismatch(f"位置 {self._position - 1} 的 HTTP 方法、URL 或请求体不匹配")
        if not entry.complete or entry.body_encoding != "decoded":
            raise ReplayMismatch(f"位置 {self._position - 1} 的 HTTP 响应不完整")
        if "location" in headers:
            headers["location"] = headers["location"].replace("[secret]", OFFLINE_CREDENTIAL)
        return httpx.Response(entry.status, headers=headers, content=body)

    def execute(self, sql: str, parameters: Sequence[Any] = (), /) -> _Rows:
        raw = self.take("sql")
        try:
            entry = _SqlEntry.model_validate_json(raw)
        except ValueError as error:
            raise ReplayMismatch("录制的 SQLite 输入结构无效") from error
        actual_parameters = json.dumps([_sql_value(value) for value in parameters])
        if sql != entry.sql or actual_parameters != json.dumps(entry.parameters):
            raise ReplayMismatch(f"位置 {self._position - 1} 的 SQLite 查询或参数不匹配")
        return _Rows([tuple(_sqlite_value(value) for value in row) for row in entry.rows])
