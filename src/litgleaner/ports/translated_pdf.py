"""矢量译文 PDF 的渲染边界。"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, Protocol

PdfMode = Literal["translated", "bilingual"]


@dataclass(frozen=True)
class PdfOverlay:
    page: int
    bbox: tuple[int, int, int, int]
    text: str


class TranslatedPdfRenderer(Protocol):
    version: str

    def page_count(self, source: bytes) -> int: ...
    def render(
        self, source: bytes, overlays: Sequence[PdfOverlay], mode: PdfMode, fingerprint: str = ""
    ) -> bytes: ...
