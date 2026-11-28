import hashlib
import hmac
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlsplit

import httpx

from litgleaner.domain.errors import ConfigError


def _hmac(key: bytes, value: str) -> bytes:
    return hmac.new(key, value.encode(), hashlib.sha256).digest()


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

    def _url(self, key: str) -> str:
        if not key or key.startswith("/") or any(part in {".", ".."} for part in key.split("/")):
            raise ValueError("无效的存储键")
        object_key = "/".join(part for part in (self._prefix, key) if part)
        endpoint = urlsplit(self._endpoint)
        host = endpoint.netloc if self._path_style else f"{self._bucket}.{endpoint.netloc}"
        path = endpoint.path + (f"/{self._bucket}" if self._path_style else "") + "/" + object_key
        return f"{endpoint.scheme}://{host}{quote(path, safe='/~')}"

    def _headers(self, method: str, url: str, content: bytes) -> dict[str, str]:
        now = self._clock().astimezone(UTC)
        stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
        payload = hashlib.sha256(content).hexdigest()
        parsed = urlsplit(url)
        headers = {"host": parsed.netloc, "x-amz-content-sha256": payload, "x-amz-date": stamp}
        names = ";".join(sorted(headers))
        canonical_headers = "".join(f"{name}:{headers[name]}\n" for name in sorted(headers))
        canonical = "\n".join((method, parsed.path, "", canonical_headers, names, payload))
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

    def _request(self, method: str, key: str, content: bytes = b"") -> httpx.Response:
        url = self._url(key)
        return self._client.request(
            method, url, content=content, headers=self._headers(method, url, content)
        )

    def put(self, key: str, content: bytes) -> None:
        self._request("PUT", key, content).raise_for_status()

    def get(self, key: str) -> bytes:
        response = self._request("GET", key)
        if response.status_code == 404:
            raise FileNotFoundError(key)
        response.raise_for_status()
        return response.content

    def exists(self, key: str) -> bool:
        response = self._request("HEAD", key)
        if response.status_code == 404:
            return False
        response.raise_for_status()
        return True

    def delete(self, key: str) -> None:
        response = self._request("DELETE", key)
        if response.status_code != 404:
            response.raise_for_status()

    def close(self) -> None:
        self._client.close()
