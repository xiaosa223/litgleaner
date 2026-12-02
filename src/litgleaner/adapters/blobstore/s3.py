import hashlib
import hmac
from collections.abc import Callable, Iterator, Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlsplit
from xml.etree.ElementTree import Element, ParseError, fromstring

import httpx

from litgleaner.domain.errors import (
    AuthFailed,
    ConfigError,
    PermanentError,
    SchemaChanged,
    TransientError,
)
from litgleaner.ports.blobstore import BlobEntry


def _hmac(key: bytes, value: str) -> bytes:
    return hmac.new(key, value.encode(), hashlib.sha256).digest()


def _validate_key(key: str) -> None:
    if any(part in {"", ".", ".."} for part in key.split("/")) or "\\" in key or ":" in key:
        raise ValueError("无效的存储键")


def _entry(element: Element, base: str, prefix: str) -> BlobEntry | None:
    key = element.findtext("{*}Key", "")
    if not key.startswith(prefix) or not key:
        raise ValueError("invalid object prefix")
    relative = key.removeprefix(base)
    if not relative or relative.endswith("/"):
        return None
    _validate_key(relative)
    size = int(element.findtext("{*}Size", ""))
    modified = datetime.fromisoformat(element.findtext("{*}LastModified", ""))
    if size < 0 or modified.tzinfo is None:
        raise ValueError("invalid object metadata")
    return BlobEntry(relative, size, modified)


def _listing(data: bytes, base: str, prefix: str) -> tuple[list[BlobEntry], str]:
    try:
        root = fromstring(data)
        truncated = root.findtext("{*}IsTruncated")
        token = root.findtext("{*}NextContinuationToken", "")
        if (
            root.tag.rsplit("}", 1)[-1] != "ListBucketResult"
            or truncated not in {"true", "false"}
            or (truncated == "true" and not token)
        ):
            raise ValueError("invalid listing")
        entries = [
            entry for node in root.findall("{*}Contents") if (entry := _entry(node, base, prefix))
        ]
        return entries, token if truncated == "true" else ""
    except (ParseError, ValueError):
        raise SchemaChanged("对象存储返回了无效的对象清单") from None


class S3BlobStore:
    def __init__(
        self,
        options: Mapping[str, Any],
        *,
        access_key_id: str,
        secret_access_key: str,
        transport: httpx.BaseTransport | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:
        self._bucket = str(options.get("bucket", ""))
        self._region = str(options.get("region", "us-east-1"))
        self._prefix = str(options.get("prefix", "")).strip("/")
        self._endpoint = str(
            options.get("endpoint_url", f"https://s3.{self._region}.amazonaws.com")
        ).rstrip("/")
        self._path_style = bool(options.get("path_style", True))
        parsed = urlsplit(self._endpoint)
        if (
            not self._bucket
            or "/" in self._bucket
            or not access_key_id
            or not secret_access_key
            or parsed.scheme not in {"https", "http"}
            or not parsed.hostname
            or "@" in parsed.netloc
            or parsed.query
            or parsed.fragment
        ):
            raise ConfigError("对象存储配置无效")
        self._access, self._secret = access_key_id, secret_access_key
        self._clock = clock
        self._client = httpx.Client(transport=transport, timeout=30, follow_redirects=False)

    def _url(self, key: str | None, query: Mapping[str, str]) -> str:
        endpoint = urlsplit(self._endpoint)
        host = endpoint.netloc if self._path_style else f"{self._bucket}.{endpoint.netloc}"
        path = endpoint.path + (f"/{self._bucket}" if self._path_style else "")
        if key is not None:
            _validate_key(key)
            path += "/" + "/".join(part for part in (self._prefix, key) if part)
        encoded = "&".join(
            f"{name}={quote(value, safe='')}" for name, value in sorted(query.items())
        )
        url = f"{endpoint.scheme}://{host}{quote(path or '/', safe='/~')}"
        return f"{url}?{encoded}" if encoded else url

    def _headers(self, method: str, url: str, content: bytes) -> dict[str, str]:
        now = self._clock().astimezone(UTC)
        stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
        payload = hashlib.sha256(content).hexdigest()
        parsed = urlsplit(url)
        headers = {"host": parsed.netloc, "x-amz-content-sha256": payload, "x-amz-date": stamp}
        names = ";".join(sorted(headers))
        canonical_headers = "".join(f"{name}:{headers[name]}\n" for name in sorted(headers))
        canonical = "\n".join(
            (method, parsed.path, parsed.query, canonical_headers, names, payload)
        )
        scope = f"{day}/{self._region}/s3/aws4_request"
        to_sign = (
            f"AWS4-HMAC-SHA256\n{stamp}\n{scope}\n{hashlib.sha256(canonical.encode()).hexdigest()}"
        )
        signing = _hmac(
            _hmac(_hmac(_hmac(("AWS4" + self._secret).encode(), day), self._region), "s3"),
            "aws4_request",
        )
        signature = hmac.new(signing, to_sign.encode(), hashlib.sha256).hexdigest()
        headers["Authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={self._access}/{scope}, "
            f"SignedHeaders={names}, Signature={signature}"
        )
        return headers

    def _request(
        self, method: str, key: str | None, content: bytes = b"", /, **query: str
    ) -> httpx.Response:
        url = self._url(key, query)
        try:
            response = self._client.request(
                method, url, content=content, headers=self._headers(method, url, content)
            )
        except (httpx.InvalidURL, httpx.UnsupportedProtocol):
            raise ConfigError("对象存储地址无效") from None
        except httpx.RequestError:
            raise TransientError("对象存储请求失败") from None
        status = response.status_code
        if response.is_success or (status == 404 and key is not None and method != "PUT"):
            return response
        message = f"对象存储请求失败（HTTP {status}）"
        if status in {401, 403}:
            raise AuthFailed(message)
        if status in {408, 429} or status >= 500:
            raise TransientError(message)
        raise PermanentError(message)

    def put(self, key: str, content: bytes) -> None:
        self._request("PUT", key, content)

    def get(self, key: str) -> bytes:
        response = self._request("GET", key)
        if response.status_code == 404:
            raise FileNotFoundError(key)
        return response.content

    def exists(self, key: str) -> bool:
        return self._request("HEAD", key).status_code != 404

    def delete(self, key: str) -> None:
        self._request("DELETE", key)

    def size(self, key: str) -> int:
        response = self._request("HEAD", key)
        if response.status_code == 404:
            return 0
        try:
            size = int(response.headers["content-length"])
            if size >= 0:
                return size
        except (KeyError, ValueError):
            pass
        raise SchemaChanged("对象存储返回了无效的对象大小")

    def entries(self, prefix: str = "") -> Iterator[BlobEntry]:
        if prefix:
            _validate_key(prefix.removesuffix("/"))
        base = f"{self._prefix}/" if self._prefix else ""
        query = {"list-type": "2", "prefix": base + prefix}
        seen: set[str] = set()
        while True:
            entries, token = _listing(
                self._request("GET", None, **query).content, base, base + prefix
            )
            yield from entries
            if not token:
                return
            if token in seen:
                raise SchemaChanged("对象存储返回了重复的分页游标")
            seen.add(token)
            query["continuation-token"] = token

    def close(self) -> None:
        self._client.close()
