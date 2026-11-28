import base64
import hashlib
from collections.abc import Mapping
from typing import Any

import httpx

from litgleaner.adapters.images.raster import encode_png
from litgleaner.domain.errors import ConfigError
from litgleaner.ports.images import GeneratedImage


class CompatImageGenerator:
    def __init__(
        self,
        options: Mapping[str, Any],
        *,
        api_key: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        base = str(options.get("base_url", "")).rstrip("/")
        self._model = str(options.get("model", ""))
        if not base or not self._model:
            raise ConfigError("图像生成需要 base_url 和 model")
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._client = httpx.Client(
            base_url=base + "/",
            headers=headers,
            transport=transport,
            timeout=120,
            follow_redirects=False,
        )

    def generate_frame(self, prompt: str, *, size: str = "256x256") -> GeneratedImage:
        response = self._client.post(
            "images/generations",
            json={
                "model": self._model,
                "prompt": prompt,
                "size": size,
                "n": 1,
                "response_format": "b64_json",
            },
        )
        response.raise_for_status()
        data = response.json()["data"][0]
        content = base64.b64decode(data["b64_json"], validate=True)
        return GeneratedImage(content)

    def close(self) -> None:
        self._client.close()


class FakeImageGenerator:
    def generate_frame(self, prompt: str, *, size: str = "256x256") -> GeneratedImage:
        width, height = (int(part) for part in size.split("x"))
        color = hashlib.sha256(prompt.encode()).digest()[:3]
        return GeneratedImage(encode_png(width, height, color * (width * height)))
