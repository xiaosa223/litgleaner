import base64
import hashlib
import json
from contextlib import ExitStack
from dataclasses import replace

import httpx
import pytest
import zstandard

from litgleaner.adapters.common.source_replay import (
    OFFLINE_CREDENTIAL,
    RecordedInputs,
    ReplayMismatch,
    verify_inputs,
)
from litgleaner.ports.source_capture import CaptureAttempt, CapturedInput, CaptureScope


class Blobs:
    def __init__(self, content):
        self.content = content
        self.reads = []

    def get(self, key):
        self.reads.append(key)
        return self.content[key]


def attempt():
    return CaptureAttempt(
        "capture",
        "test",
        {},
        "query-hash",
        None,
        CaptureScope("discover", {}),
        None,
        "2026-11-03T01:00:00+00:00",
    )


def saved(kind, raw, position=0):
    return CapturedInput(
        "capture", position, kind, str(position), hashlib.sha256(raw).hexdigest(), len(raw)
    )


@pytest.mark.parametrize(
    "mode", ["empty", "order", "owner", "size", "digest", "invalid_zstd", "trailing"]
)
def test_invalid_input_indexes_or_bytes_fail_closed(mode):
    raw = b"archived"
    item = saved("file", raw)
    compressed = zstandard.ZstdCompressor().compress(raw)
    items = (item,)
    if mode == "empty":
        items = ()
    elif mode == "order":
        items = (replace(item, position=1),)
    elif mode == "owner":
        items = (replace(item, attempt_id="different"),)
    elif mode == "size":
        items = (replace(item, size=item.size + 1),)
    elif mode == "digest":
        items = (replace(item, sha256="0" * 64),)
    elif mode == "invalid_zstd":
        compressed = b"not zstd"
    else:
        compressed += b"unverified trailing content"
    with pytest.raises(ReplayMismatch):
        verify_inputs(attempt(), items, Blobs({item.blob_key: compressed}))


def test_verification_reads_every_blob_before_parser_consumption():
    items = (saved("file", b"first"), saved("today", b'"2024-01-01"', 1))
    blobs = Blobs(
        {
            "0": zstandard.ZstdCompressor().compress(b"first"),
            "1": zstandard.ZstdCompressor().compress(b'"2024-01-01"'),
        }
    )
    verified = verify_inputs(attempt(), items, blobs)
    assert blobs.reads == ["0", "1"]
    with ExitStack() as resources:
        recording = RecordedInputs(attempt(), verified, resources)
        with pytest.raises(ReplayMismatch, match="类型"):
            recording.take("today")
        assert recording.take("file") == b"first"
        with pytest.raises(ReplayMismatch, match="未消费"):
            recording.finish()
        assert recording.take("today") == b'"2024-01-01"'
        recording.finish()
        with pytest.raises(ReplayMismatch, match="缺少"):
            recording.take("file")


def _http_entry(**changes):
    return json.dumps(
        {
            "schema": 1,
            "method": "GET",
            "url": "https://recorded.invalid/works?api_key=[secret]",
            "request_body": "",
            "status": 200,
            "headers": {"content-type": "application/json; charset=iso-8859-1"},
            "body": base64.b64encode(b'{"title":"caf\xe9"}').decode(),
            "complete": True,
            "body_encoding": "decoded",
            **changes,
        }
    ).encode()


@pytest.mark.parametrize(
    "change",
    [
        {"schema": 2},
        {"complete": False},
        {"body_encoding": "omitted-encoded"},
        {"method": "POST"},
        {"url": "https://unexpected.invalid/works"},
        {"request_body": base64.b64encode(b"different").decode()},
        {"body": "bad-base64"},
    ],
)
def test_http_replay_requires_exact_method_url_body_and_complete_supported_format(change):
    with ExitStack() as resources:
        recording = RecordedInputs(attempt(), (("http", _http_entry(**change)),), resources)
        request = httpx.Request(
            "GET", "https://recorded.invalid/works", params={"api_key": OFFLINE_CREDENTIAL}
        )
        with pytest.raises(ReplayMismatch):
            recording.respond(request)


def test_http_replay_returns_original_response_bytes_and_headers():
    with ExitStack() as resources:
        recording = RecordedInputs(attempt(), (("http", _http_entry()),), resources)
        request = httpx.Request(
            "GET", "https://recorded.invalid/works", params={"api_key": OFFLINE_CREDENTIAL}
        )
        response = recording.respond(request)
        assert response.content == b'{"title":"caf\xe9"}'
        assert response.text == '{"title":"café"}'
        recording.finish()


@pytest.mark.parametrize(
    "change",
    [{"schema": 2}, {"sql": "SELECT other"}, {"parameters": [2]}, {"rows": [[{"type": "unsafe"}]]}],
)
def test_sql_replay_rejects_changed_queries_bindings_schema_and_values(change):
    raw = json.dumps(
        {"schema": 1, "sql": "SELECT ?", "parameters": [1], "rows": [[1]], **change}
    ).encode()
    with ExitStack() as resources:
        recording = RecordedInputs(attempt(), (("sql", raw),), resources)
        with pytest.raises(ReplayMismatch):
            recording.execute("SELECT ?", [1])


def test_sql_replay_restores_binary_and_null_values():
    raw = json.dumps(
        {
            "schema": 1,
            "sql": "SELECT ?",
            "parameters": [{"type": "bytes", "base64": "AP8="}],
            "rows": [[{"type": "bytes", "base64": "AP8="}, None, "text", 1, 1.25]],
        }
    ).encode()
    with ExitStack() as resources:
        recording = RecordedInputs(attempt(), (("sql", raw),), resources)
        assert recording.execute("SELECT ?", [b"\x00\xff"]).fetchall() == [
            (b"\x00\xff", None, "text", 1, 1.25)
        ]
        recording.finish()
