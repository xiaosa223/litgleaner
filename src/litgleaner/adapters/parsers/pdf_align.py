import io
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import accumulate, pairwise

from pypdf import PdfReader

from litgleaner.adapters.parsers.pdf_layout import Box, block_bbox, page_lines
from litgleaner.adapters.parsers.pdf_text import DEFAULT_MAX_PAGES
from litgleaner.domain.document import Block


def _match_text(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


@dataclass(frozen=True)
class _Page:
    text: str
    ends: tuple[int, ...]
    boxes: tuple[Box | None, ...]

    @staticmethod
    def from_lines(lines: Sequence[tuple[str, Box | None]]) -> "_Page":
        parts = [(text, box) for raw, box in lines if (text := _match_text(raw))]
        return _Page(
            "".join(text for text, _ in parts),
            tuple(accumulate(len(text) for text, _ in parts)),
            tuple(box for _, box in parts),
        )


def _pages(pdf: bytes | None) -> list[_Page]:
    if pdf is None:
        return []
    try:
        pages = PdfReader(io.BytesIO(pdf)).pages
        return [_Page.from_lines(page_lines(page)) for page in pages[:DEFAULT_MAX_PAGES]]
    except Exception:
        return []


def align_blocks_to_pdf(blocks: Sequence[Block], pdf: bytes | None) -> tuple[Block, ...]:
    aligned = [replace(block, page=0, bbox=None) for block in blocks]
    pages = _pages(pdf)
    anchors: list[tuple[int, int]] = []
    start_page, offset = 0, 0
    for index, block in enumerate(blocks):
        text = _match_text(block.caption or block.text)
        if not text:
            continue
        for number in range(start_page, len(pages)):
            page = pages[number]
            start = page.text.find(text, offset if number == start_page else 0)
            if start < 0:
                continue
            start_page, offset = number, start + len(text)
            first = bisect_right(page.ends, start)
            last = bisect_left(page.ends, offset)
            aligned[index] = replace(
                block, page=number, bbox=block_bbox(page.boxes[first : last + 1])
            )
            anchors.append((index, number))
            break
    _interpolate(aligned, anchors)
    return tuple(aligned)


def _interpolate(blocks: list[Block], anchors: list[tuple[int, int]]) -> None:
    if not anchors:
        return
    _, first_page = anchors[0]
    _, last_page = anchors[-1]
    boundaries = [(-1, first_page), *anchors, (len(blocks), last_page)]
    for (start, low), (end, high) in pairwise(boundaries):
        for index in range(start + 1, end):
            page = low + (index - start) * (high - low) // (end - start)
            blocks[index] = replace(blocks[index], page=page)
