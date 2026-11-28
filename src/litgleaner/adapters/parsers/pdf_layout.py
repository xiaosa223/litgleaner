"""从 PDF 文字层估算每行、每段在页面上的位置，供原版视图放按钮和覆盖译文。

左、上、下边来自文字矩阵，是准确的；右边按字体的字宽表累加，查不到时按平均字宽估计。
空间不连续的文字片段分行，保留全部文字。旋转页、竖排文字不给坐标，宁缺勿错。
"""

import math
import unicodedata
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from pypdf import PageObject
from pypdf._cmap import get_encoding
from pypdf.generic._font import Font

_ASCENT = 0.8  # 基线以上占字号的比例
_DESCENT = 0.2
_NARROW = 0.5  # 没有字宽表时，西文字宽约半个字号，中日韩全角字约一个字号
_UPRIGHT = 0.1  # 矩阵里旋转分量超过这个比例就当作斜排或竖排
_SCALE = 1000
_MARGIN = 50  # 准确的边越出页面这么多，就当作页面外的文字，宁可不给坐标

# 片段坐标是 PDF 单位（y 向上：x0, 下边, x1, 上边）；行坐标换成千分比（y 向下）
Box = tuple[float, float, float, float]
# 单个字符的宽度，单位是字号
Widths = Callable[[str], float]


def _guess(char: str) -> float:
    return 1.0 if unicodedata.east_asian_width(char) in "WF" else _NARROW


def _resource_widths(font: Any) -> Widths:
    try:
        metrics = Font.from_font_resource(font)
        widths = {
            char: value / 1000
            for char, value in metrics.character_widths.items()
            if char != "default" and math.isfinite(value) and value >= 0
        }
    except Exception:
        return _guess
    return lambda char: widths.get(char, _guess(char))


def _encoded_widths(font: Any, table: Sequence[float], first: int, average: float) -> Widths:
    try:
        encoding, character_map = get_encoding(font)
        if not isinstance(encoding, dict):
            return lambda char: math.nan
        widths: dict[str, float] = {}
        for code, value in enumerate(table, first):
            raw = encoding.get(code, chr(code))
            decoded = "".join(character_map.get(char, char) for char in raw)
            if len(decoded) != 1:
                return lambda char: math.nan
            if math.isfinite(value) and value > 0:
                conflicting = decoded in widths and widths[decoded] != value
                widths[decoded] = math.nan if conflicting else value
    except Exception:
        return lambda char: math.nan
    fallback = math.nan if "/Encoding" in font or "/ToUnicode" in font else average
    return lambda char: widths.get(char, fallback)


def _font_widths(font: Any) -> Widths:
    """优先用显式字宽表，再读取字体资源度量（含核心字体 AFM），最后估计。"""
    try:
        table = [float(w) / 1000 for w in font["/Widths"]]
        first = int(font.get("/FirstChar", 0))
    except Exception:
        return _resource_widths(font)
    known = [w for w in table if math.isfinite(w) and w > 0]
    if not known:
        return _guess
    return _encoded_widths(font, table, first, sum(known) / len(known))


# 片段起点：x, 下边, 上边, 每单位字宽对应的横向长度
Origin = tuple[float, float, float, float]


@dataclass(frozen=True)
class _Fragment:
    text: str
    origin: Origin | None
    widths: Widths


def _origin(cm: Sequence[float], tm: Sequence[float], size: float) -> Origin | None:
    a = tm[0] * cm[0] + tm[1] * cm[2]
    b = tm[0] * cm[1] + tm[1] * cm[3]
    c = tm[2] * cm[0] + tm[3] * cm[2]
    d = tm[2] * cm[1] + tm[3] * cm[3]
    if size <= 0 or a <= 0 or d <= 0 or abs(b) > _UPRIGHT * a or abs(c) > _UPRIGHT * d:
        return None
    x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
    y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
    height = size * d
    origin = (x, y - _DESCENT * height, y + _ASCENT * height, size * a)
    return origin if all(math.isfinite(v) for v in origin) else None


def _union(boxes: Sequence[Box]) -> Box:
    return (
        min(b[0] for b in boxes),
        min(b[1] for b in boxes),
        max(b[2] for b in boxes),
        max(b[3] for b in boxes),
    )


def _char_boxes(fragments: Sequence[_Fragment]) -> list[Box | None]:
    """从片段起点按字宽逐字累加出每个字符的位置，换行和空白没有位置。"""
    chars: list[Box | None] = []
    for fragment in fragments:
        if fragment.origin is None:
            chars.extend([None] * len(fragment.text))
            continue
        x, bottom, top, unit = fragment.origin
        positioned = True
        for char in fragment.text:
            advance = fragment.widths(char) * unit
            valid = math.isfinite(advance) and advance >= 0
            end = x + advance if valid else x
            positioned = positioned and valid and char not in "\r\n"
            chars.append(None if char.isspace() or not positioned else (x, bottom, end, top))
            x = end
    return chars


def _normalize(box: Box, page: PageObject) -> Box | None:
    """PDF 坐标换成千分比、原点在左上（ARCHITECTURE 9.1）：x0, 上边, x1, 下边。"""
    crop = page.cropbox
    left, top = float(crop.left), float(crop.top)
    width, height = float(crop.width), float(crop.height)
    if width <= 0 or height <= 0:
        return None
    x0, y0, x1, y1 = box
    scaled = (
        (x0 - left) / width * _SCALE,
        (top - y1) / height * _SCALE,
        (x1 - left) / width * _SCALE,
        (top - y0) / height * _SCALE,
    )
    # 左、上、下边来自文字矩阵，越出页面说明是页面外的文字；右边是估计值，超出就夹到页边
    exact = (scaled[0], scaled[1], scaled[3])
    inside = all(math.isfinite(v) and -_MARGIN <= v <= _SCALE + _MARGIN for v in exact)
    return (*scaled[:2], min(scaled[2], _SCALE), scaled[3]) if inside else None


def page_lines(page: PageObject) -> list[tuple[str, Box | None]]:
    """按提取结果和片段空间分行；每行带千分比位置，算不出时为 None。"""
    fragments: list[_Fragment] = []
    fonts: dict[int, Widths] = {}

    def visit(text: str, cm: Any, tm: Any, font: Any, size: Any) -> None:
        widths = fonts.get(id(font)) if font is not None else _guess
        if widths is None:
            widths = fonts[id(font)] = _font_widths(font)
        try:
            origin = _origin(cm, tm, float(size or 0))
        except (TypeError, ValueError, IndexError):  # 矩阵或字号不像样：这一段不给坐标
            origin = None
        fragments.append(_Fragment(text, origin, widths))

    text = page.extract_text(visitor_text=visit) or ""
    chars = _char_boxes(fragments)
    # 回调拼起来和输出逐字相同才能对位；pypdf 行为变化时放弃坐标，文字照常
    usable = page.rotation % 360 == 0 and "".join(f.text for f in fragments) == text
    lines: list[tuple[str, Box | None]] = []
    offset = 0
    for raw in text.splitlines(keepends=True):
        aligned = chars[offset : offset + len(raw)] if usable else [None] * len(raw)
        offset += len(raw)
        lines.extend(_spatial_lines(raw, aligned, page))
    return lines


def _spatial_lines(
    raw: str, chars: Sequence[Box | None], page: PageObject
) -> list[tuple[str, Box | None]]:
    cuts = [0]
    previous: Box | None = None
    for index, box in enumerate(chars):
        if box is None:
            continue
        if previous is not None:
            height = max(previous[3] - previous[1], box[3] - box[1])
            separate = box[1] >= previous[3] or box[3] <= previous[1]
            gap = box[0] - previous[2]
            if separate or gap > 2 * height or gap < -height:
                cuts.append(index)
        previous = box
    cuts.append(len(raw))
    lines: list[tuple[str, Box | None]] = []
    for start, end in pairwise(cuts):
        text = raw[start:end].strip()
        boxes = [box for box in chars[start:end] if box is not None]
        complete = all(
            char.isspace() or box is not None
            for char, box in zip(raw[start:end], chars[start:end], strict=True)
        )
        if text:
            bbox = _normalize(_union(boxes), page) if boxes and complete else None
            lines.append((text, bbox))
    return lines


def _rounded(box: Box) -> tuple[int, int, int, int] | None:
    x0, y0, x1, y1 = (
        min(_SCALE, max(0, rounding(value)))
        for value, rounding in zip(box, (math.floor, math.floor, math.ceil, math.ceil), strict=True)
    )
    return (x0, y0, x1, y1) if x1 > x0 and y1 > y0 else None


def block_bbox(boxes: Sequence[Box | None]) -> tuple[int, int, int, int] | None:
    """若干行的千分比位置合成块坐标，取整并限制在页面内。"""
    known = [b for b in boxes if b is not None]
    return _rounded(_union(known)) if known and len(known) == len(boxes) else None


def region_bbox(boxes: Sequence[Box | None]) -> tuple[int, int, int, int] | None:
    """上下错落的几部分（如公式）合成一个区域，不按栏切开。"""
    known = [b for b in boxes if b is not None]
    return _rounded(_union(known)) if known else None
