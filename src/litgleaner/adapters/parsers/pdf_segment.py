"""按版面切分文字层的行：分栏、行距、首行缩进、公式行、页眉页脚和页脚注。

行坐标是千分比、原点在左上（pdf_layout.Box 的约定）。只看几何和少量文字特征，不猜语义。
"""

import re
import statistics
from collections.abc import Sequence
from dataclasses import dataclass

from litgleaner.adapters.parsers.pdf_layout import Box

Line = tuple[str, Box | None]

_TOP_BAND = 60
_BOTTOM_BAND = 955
_ISOLATION = 1.5
_GAP = 0.8
_INDENT = 0.8
_RISE = 0.5
_MATH_NEAR = 2.5
_MATH_REACH = 100
_SMALL_PRINT = 0.88
_FRAGMENT_CHARS = 20
_PAGE_NUMBER = re.compile(r"^\d{1,4}$")
_BODY = (100, 900)
_LOWER_HALF = 500
_MATH_MARKS = frozenset("=∑∫∏√ϵλ∈≤≥→←±×÷∂∞≈≠ˆ^")
_EQUATION_NUMBER = re.compile(r"\(\d+[a-z]?\)\s*$")
_WORD = re.compile(r"[A-Za-z]{3,}")
_LETTERS = re.compile(r"[A-Za-z]{2}")
_SENTENCE_END = (".", "。", "?", "!", ":")


def _height(box: Box) -> float:
    return box[3] - box[1]


def drop_furniture(lines: Sequence[Line]) -> list[Line]:
    """页眉页脚与 MinerU 一样不输出：页脚带里的行、页面上下边缘的页码、页顶带里和正文隔开的行。"""
    tops = sorted(box[1] for _, box in lines if box is not None)

    def furniture(text: str, box: Box | None) -> bool:
        if box is None:
            return False
        edge_number = bool(_PAGE_NUMBER.match(text)) and not _BODY[0] < box[1] < _BODY[1]
        if box[1] >= _BOTTOM_BAND or edge_number:
            return True
        below = next((top for top in tops if top >= box[3]), None)
        isolated = below is None or below - box[3] >= _ISOLATION * _height(box)
        return box[3] <= _TOP_BAND and isolated

    return [(text, box) for text, box in lines if not furniture(text, box)]


def _drop_cap(text: str) -> bool:
    stripped = text.strip()
    return len(stripped) == 1 and stripped.isupper()


def is_math(text: str) -> bool:
    """公式行：带运算符号或公式编号、几乎没有单词；单独一个大写字母是首字下沉，不算。"""
    stripped = text.strip()
    if _drop_cap(stripped):
        return False
    marked = (
        any(mark in stripped for mark in _MATH_MARKS)
        or bool(_EQUATION_NUMBER.search(stripped))
        or (len(stripped) <= 3 and not _LETTERS.search(stripped))
    )
    return marked and len(_WORD.findall(stripped)) <= 1


def is_fragment(text: str) -> bool:
    """公式里的条件和分支（“0, otherwise.”）：很短、最多一个单词，单看不像公式。"""
    stripped = text.strip()
    return len(stripped) <= _FRAGMENT_CHARS and len(_WORD.findall(stripped)) <= 1


def math_continues(previous: Box | None, line: Line) -> bool:
    """公式的各部分上下错落，只要离得近就算同一个公式；靠栏右缘的公式编号可以离得远。"""
    text, box = line
    if previous is None or box is None:
        return True
    reach = _MATH_NEAR * max(_height(previous), _height(box))
    vertical = max(box[1] - previous[3], previous[1] - box[3])
    horizontal = max(box[0] - previous[2], previous[0] - box[2])
    numbered = bool(_EQUATION_NUMBER.fullmatch(text.strip()))
    return vertical <= reach and (numbered or horizontal <= _MATH_REACH)


def starts_new_block(previous: Line, line: Line) -> bool:
    """换栏（往上跳或左右不重叠）、行距明显变大、句末之后的首行缩进，都另起一块。"""
    (previous_text, previous_box), (_, box) = previous, line
    if previous_box is None or box is None or _drop_cap(previous_text):
        return False
    height = _height(previous_box)
    if box[1] < previous_box[1] - _RISE * height:
        return True
    if min(previous_box[2], box[2]) <= max(previous_box[0], box[0]):
        return True
    if box[1] - previous_box[3] > _GAP * height:
        return True
    indented = box[0] - previous_box[0] > _INDENT * height
    return indented and previous_text.rstrip().endswith(_SENTENCE_END)


@dataclass(frozen=True)
class Segment:
    kind: str
    lines: tuple[Line, ...]

    def line_height(self) -> float | None:
        heights = [_height(box) for _, box in self.lines if box is not None]
        return statistics.median(heights) if heights else None

    def top(self) -> float | None:
        tops = [box[1] for _, box in self.lines if box is not None]
        return min(tops) if tops else None


def body_first(segments: Sequence[Segment]) -> list[Segment]:
    """页面下半部分字号明显偏小的正文块（脚注、版权说明）排到本页正文之后。"""
    heights = [h for s in segments if s.kind == "text" and (h := s.line_height()) is not None]
    if not heights:
        return list(segments)
    body = statistics.median(heights)

    def small_print(segment: Segment) -> bool:
        height, top = segment.line_height(), segment.top()
        return (
            segment.kind == "text"
            and height is not None
            and top is not None
            and height < _SMALL_PRINT * body
            and top >= _LOWER_HALF
        )

    return [s for s in segments if not small_print(s)] + [s for s in segments if small_print(s)]
