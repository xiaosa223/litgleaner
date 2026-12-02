import base64
import hashlib
import math
from collections.abc import Mapping
from typing import Any

import httpx

from litgleaner.adapters.images.raster import encode_png
from litgleaner.domain.errors import AuthFailed, ConfigError, PermanentError, TransientError
from litgleaner.ports.images import GeneratedImage, InvalidImageResponse


class CompatImageGenerator:
    def __init__(
        self,
        options: Mapping[str, Any],
        *,
        api_key: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        base = str(options.get("base_url", "")).rstrip("/")
        self.model = str(options.get("model", ""))
        if not base or not self.model:
            raise ConfigError("图像生成需要 base_url 和 model")
        price = options.get("frame_cost_usd")
        if price is not None and (
            type(price) not in (float, int) or not math.isfinite(price) or price < 0
        ):
            raise ConfigError("图像生成每帧价格必须为有限的非负美元金额")
        self.frame_cost_usd: float | None = float(price) if price is not None else None
        self._base = base
        self._headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._transport = transport
        self._client: httpx.Client | None = None

    def _session(self) -> httpx.Client:
        if self._client is None:
            self._client = httpx.Client(
                base_url=self._base + "/",
                headers=self._headers,
                transport=self._transport,
                timeout=120,
                follow_redirects=False,
            )
        return self._client

    def generate_frame(self, prompt: str, *, size: str = "256x256") -> GeneratedImage:
        try:
            response = self._session().post(
                "images/generations",
                json={
                    "model": self.model,
                    "prompt": prompt,
                    "size": size,
                    "n": 1,
                    "response_format": "b64_json",
                },
            )
        except (httpx.RequestError, httpx.InvalidURL):
            raise TransientError("图像生成连接失败") from None
        status = response.status_code
        if status in (401, 403):
            raise AuthFailed("图像生成认证失败")
        if status in (408, 429) or status >= 500:
            raise TransientError(f"图像生成暂时失败（HTTP {status}）")
        if not response.is_success:
            raise PermanentError(f"图像生成请求失败（HTTP {status}）")
        try:
            content = base64.b64decode(response.json()["data"][0]["b64_json"], validate=True)
            if not content.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("invalid PNG signature")
        except (ValueError, KeyError, IndexError, TypeError):
            raise InvalidImageResponse("图像生成返回的图像无效") from None
        return GeneratedImage(content)

    def close(self) -> None:
        try:
            if self._client is not None:
                self._client.close()
        except httpx.HTTPError:
            raise TransientError("图像生成客户端关闭失败") from None


class FakeImageGenerator:
    model = "fake-image"
    frame_cost_usd: float | None = 0.0

    def generate_frame(self, prompt: str, *, size: str = "256x256") -> GeneratedImage:
        width, height = (int(part) for part in size.split("x"))
        color = hashlib.sha256(prompt.encode()).digest()[:3]
        return GeneratedImage(encode_png(width, height, color * (width * height)))

    def close(self) -> None:
        pass
