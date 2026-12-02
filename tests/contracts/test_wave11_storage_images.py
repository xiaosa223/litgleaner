import base64
import hashlib
from datetime import UTC, datetime

import httpx
import pytest

from litgleaner.adapters.blobstore.s3 import S3BlobStore
from litgleaner.adapters.images.compat_image import CompatImageGenerator, FakeImageGenerator
from litgleaner.adapters.images.gif89a import Gif89aEncoder, encode_rgb_frames
from litgleaner.adapters.images.raster import decode_png
from litgleaner.domain.errors import AuthFailed, TransientError
from litgleaner.infra.storage import upload_snapshot


def test_signed_storage_round_trip_and_snapshot(tmp_path):
    requests, objects = [], {}

    def remote(request):
        requests.append(request)
        key = request.url.path
        if request.method == "PUT":
            objects[key] = request.content
            return httpx.Response(200)
        if request.method == "DELETE":
            objects.pop(key, None)
            return httpx.Response(204)
        return httpx.Response(200, content=objects[key]) if key in objects else httpx.Response(404)

    store = S3BlobStore(
        {"endpoint_url": "https://objects.invalid", "bucket": "papers", "prefix": "private"},
        access_key_id="access",
        secret_access_key="offline-secret",
        clock=lambda: datetime(2026, 1, 1, tzinfo=UTC),
        transport=httpx.MockTransport(remote),
    )
    store.put("a space/file.pdf", b"pdf")
    assert store.exists("a space/file.pdf") and store.get("a space/file.pdf") == b"pdf"
    request = requests[0]
    assert request.url.raw_path == b"/papers/private/a%20space/file.pdf"
    assert request.headers["x-amz-content-sha256"] == hashlib.sha256(b"pdf").hexdigest()
    assert "20260101/us-east-1/s3/aws4_request" in request.headers["Authorization"]
    assert "Signature=" in request.headers["Authorization"]
    snapshot = tmp_path / "snapshot.db"
    snapshot.write_bytes(b"sqlite-snapshot")
    assert upload_snapshot(store, snapshot) == "snapshots/snapshot.db"
    assert store.get("snapshots/snapshot.db") == b"sqlite-snapshot"
    store.delete("a space/file.pdf")
    assert not store.exists("a space/file.pdf")
    with pytest.raises(FileNotFoundError):
        store.get("a space/file.pdf")
    store.close()


def test_virtual_host_and_error_not_misreported_as_absent():
    requests = []

    def denied(request):
        requests.append(request)
        return httpx.Response(403)

    store = S3BlobStore(
        {"endpoint_url": "https://objects.invalid", "bucket": "papers", "path_style": False},
        access_key_id="access",
        secret_access_key="offline-secret",
        transport=httpx.MockTransport(denied),
    )
    with pytest.raises(AuthFailed):
        store.exists("x")
    assert requests[0].url.host == "papers.objects.invalid"
    with pytest.raises(ValueError):
        store.put("../escape", b"no")
    store.close()


@pytest.mark.parametrize("status", [None, 429, 503])
def test_storage_transient_failures_do_not_expose_requests(status):
    def unavailable(request):
        if status is None:
            raise httpx.ReadTimeout("sensitive detail", request=request)
        return httpx.Response(status, text="sensitive detail")

    store = S3BlobStore(
        {"bucket": "papers", "endpoint_url": "https://objects.invalid"},
        access_key_id="access",
        secret_access_key="offline-secret",
        transport=httpx.MockTransport(unavailable),
    )
    try:
        with pytest.raises(TransientError) as failure:
            store.get("secret/object")
        assert "sensitive detail" not in str(failure.value)
        assert "secret/object" not in str(failure.value)
    finally:
        store.close()


def test_image_generation_base64_and_multiframe_gif():
    fake = FakeImageGenerator()
    first = fake.generate_frame("first", size="16x16")
    second = fake.generate_frame("second", size="16x16")
    assert first == fake.generate_frame("first", size="16x16")
    assert decode_png(first.content)[:2] == (16, 16)
    requests = []

    def image_api(request):
        requests.append(request)
        return httpx.Response(
            200, json={"data": [{"b64_json": base64.b64encode(first.content).decode()}]}
        )

    images = CompatImageGenerator(
        {"base_url": "https://images.invalid/v1", "model": "offline"},
        transport=httpx.MockTransport(image_api),
    )
    assert images.generate_frame("a frame").content == first.content
    assert requests[0].url.path == "/v1/images/generations"
    content = Gif89aEncoder().encode((first, second))
    assert content.startswith(b"GIF89a\x10\0\x10\0") and content.endswith(b";")
    assert content.count(b"!\xf9\x04") == 2
    assert b"NETSCAPE2.0" in content
    assert encode_rgb_frames(1, 1, (b"\xff\0\0\xff",)).startswith(b"GIF89a")
    with pytest.raises(ValueError):
        Gif89aEncoder().encode((first, fake.generate_frame("x", size="2x2")))
    with pytest.raises(ValueError):
        decode_png(first.content[:-10])
    images.close()


def test_image_transport_errors_are_classified():
    def unavailable(request):
        raise httpx.ConnectError("private endpoint", request=request)

    images = CompatImageGenerator(
        {"base_url": "https://images.invalid/v1", "model": "offline"},
        transport=httpx.MockTransport(unavailable),
    )
    try:
        with pytest.raises(TransientError, match="图像生成"):
            images.generate_frame("frame")
    finally:
        images.close()
