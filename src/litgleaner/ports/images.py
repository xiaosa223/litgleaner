from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class GeneratedImage:
    content: bytes
    media_type: str = "image/png"


class ImageGenerator(Protocol):
    def generate_frame(self, prompt: str, *, size: str = "256x256") -> GeneratedImage: ...


class AnimationEncoder(Protocol):
    def encode(self, frames: tuple[GeneratedImage, ...]) -> bytes: ...
