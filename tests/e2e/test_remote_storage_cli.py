from xml.etree.ElementTree import Element, SubElement, tostring

import httpx
import pytest
from typer.testing import CliRunner

from litgleaner.adapters.blobstore.s3 import S3BlobStore
from litgleaner.cli import app
from tests.e2e.test_replay_cli import _capture_interrupted_discoveries


class Bucket(httpx.MockTransport):
    def __init__(self):
        super().__init__(self.respond)
        self.objects = {}
        self.closed = 0
        self.requests = []

    def respond(self, request):
        assert request.url.host == "objects.invalid"
        assert request.headers["authorization"].startswith("AWS4-HMAC-SHA256")
        key = request.url.path.removeprefix("/papers/test/")
        self.requests.append((request.method, key))
        if request.url.params.get("list-type") == "2":
            return self.list_page(request.url.params)
        if request.method == "DELETE":
            self.objects.pop(key, None)
            return httpx.Response(204)
        if key not in self.objects:
            return httpx.Response(404)
        data = self.objects[key]
        if request.method == "HEAD":
            return httpx.Response(200, headers={"content-length": str(len(data))})
        assert request.method == "GET"
        return httpx.Response(200, content=data)

    def list_page(self, params):
        prefix = params["prefix"]
        keys = sorted(key for key in self.objects if f"test/{key}".startswith(prefix))
        offset = 1 if params.get("continuation-token") == "a+b /=?" else 0
        page = Element("ListBucketResult", xmlns="http://s3.amazonaws.com/doc/2006-03-01/")
        more = len(keys) > offset + 1
        SubElement(page, "IsTruncated").text = str(more).lower()
        if more:
            SubElement(page, "NextContinuationToken").text = "a+b /=?"
        for key in keys[offset : offset + 1]:
            entry = SubElement(page, "Contents")
            SubElement(entry, "Key").text = f"test/{key}"
            SubElement(entry, "Size").text = str(len(self.objects[key]))
            SubElement(entry, "LastModified").text = "2020-01-01T00:00:00.000Z"
        return httpx.Response(200, content=tostring(page))

    def close(self):
        self.closed += 1


@pytest.fixture
def bucket(harness, monkeypatch):
    bucket = Bucket()
    settings = {
        "backend": "s3",
        "remote": {
            "adapter": "s3",
            "options": {
                "endpoint_url": "https://objects.invalid",
                "bucket": "papers",
                "prefix": "test",
            },
        },
    }
    harness.edit_yaml("app.yaml", lambda data: data.update(storage=settings))
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test-access")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test-secret")
    create = S3BlobStore.__init__

    def init(self, *args, **kwargs):
        create(self, *args, **kwargs, transport=bucket)

    monkeypatch.setattr(S3BlobStore, "__init__", init)
    return bucket


def invoke(harness, *args):
    result = CliRunner().invoke(app, [*args, "--config", str(harness.root / "config")])
    assert result.exit_code == 0, (result.output, result.exception)
    return result.stdout


def test_stats_and_gc_use_configured_remote_inventory(harness, bucket):
    bucket.objects.update({"raw/expired": b"obsolete", "pdf/retained": b"pdf"})
    harness.ctx.blobs.put("raw/local-only", b"not part of remote stats")
    stats = invoke(harness, "stats")
    assert "blob_files\t2\n" in stats and "blob_bytes\t11\n" in stats
    assert "blob_bytes:raw\t8\n" in stats and "blob_bytes:pdf\t3\n" in stats
    assert "candidate_count\t1\n" in invoke(harness, "gc")
    assert "raw/expired" in bucket.objects
    assert "deleted_count\t1\n" in invoke(harness, "gc", "--execute")
    assert bucket.objects == {"pdf/retained": b"pdf"}
    assert harness.ctx.blobs.exists("raw/local-only")
    assert bucket.closed == 3


def test_replay_reads_configured_remote_capture_and_closes_client(harness, bucket, monkeypatch):
    _, _, older, recent, _ = _capture_interrupted_discoveries(harness, monkeypatch)
    for attempt in (older, recent):
        (item,) = harness.ctx.store.source_captures.inputs(attempt.id)
        bucket.objects[item.blob_key] = harness.ctx.blobs.get(item.blob_key)
        harness.ctx.blobs.delete(item.blob_key)
    output = invoke(harness, "replay", "alpha")
    assert f"{older.id}\tvalidated" in output and f"{recent.id}\tvalidated" in output
    assert bucket.closed == 1
