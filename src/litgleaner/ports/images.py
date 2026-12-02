from dataclasses import dataclass
from typing import Protocol

from litgleaner.domain.errors import PermanentError


class InvalidImageResponse(PermanentError):
    pass


@dataclass(frozen=True)
class GeneratedImage:
    content: bytes
    media_type: str = "image/png"


class ImageGenerator(Protocol):
    model: str
    frame_cost_usd: float | None

    def generate_frame(self, prompt: str, *, size: str = "256x256") -> GeneratedImage: ...
    def close(self) -> None: ...


class AnimationEncoder(Protocol):
    def encode(self, frames: tuple[GeneratedImage, ...]) -> bytes: ...
