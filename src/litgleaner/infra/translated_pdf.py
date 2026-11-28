"""保留原页面对象，以 PDF 文字操作符叠加译文。"""

import io
from collections.abc import Sequence

from pypdf import PageObject, PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    TextStringObject,
)

from litgleaner.domain.errors import InvalidRequest
from litgleaner.ports.translated_pdf import PdfMode, PdfOverlay


def _font() -> DictionaryObject:
    system = DictionaryObject(
        {
            NameObject("/Registry"): TextStringObject("Adobe"),
            NameObject("/Ordering"): TextStringObject("GB1"),
            NameObject("/Supplement"): NumberObject(4),
        }
    )
    descriptor = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/FontDescriptor"),
            NameObject("/FontName"): NameObject("/STSong-Light"),
            NameObject("/Flags"): NumberObject(6),
            NameObject("/FontBBox"): ArrayObject(
                [NumberObject(value) for value in (0, -250, 1000, 1000)]
            ),
            NameObject("/ItalicAngle"): NumberObject(0),
            NameObject("/Ascent"): NumberObject(880),
            NameObject("/Descent"): NumberObject(-120),
            NameObject("/CapHeight"): NumberObject(880),
            NameObject("/StemV"): NumberObject(80),
        }
    )
    descendant = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/CIDFontType0"),
            NameObject("/BaseFont"): NameObject("/STSong-Light"),
            NameObject("/CIDSystemInfo"): system,
            NameObject("/FontDescriptor"): descriptor,
            NameObject("/DW"): NumberObject(1000),
        }
    )
    return DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type0"),
            NameObject("/BaseFont"): NameObject("/STSong-Light"),
            NameObject("/Encoding"): NameObject("/UniGB-UTF16-H"),
            NameObject("/DescendantFonts"): ArrayObject([descendant]),
        }
    )


def _wrap(text: str, columns: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.splitlines():
        remaining = paragraph.strip()
        while remaining:
            end = min(columns, len(remaining))
            if end < len(remaining):
                space = remaining.rfind(" ", 0, end + 1)
                end = space if space > 0 else end
            lines.append(remaining[:end])
            remaining = remaining[end:].lstrip()
    return lines


def _layout(text: str, width: float, height: float) -> tuple[float, list[str]]:
    low, high = 0.0, min(12.0, height / 1.2, width)
    lines = [text]
    for _ in range(32):
        size = (low + high) / 2
        candidate = _wrap(text, max(1, int(width / size)))
        if len(candidate) * size * 1.2 <= height:
            low, lines = size, candidate
        else:
            high = size
    return low, lines


def _operators(page: PageObject, item: PdfOverlay) -> str:
    try:
        item.text.encode("gbk")
    except UnicodeEncodeError as error:
        raise InvalidRequest("当前矢量 PDF 字体不支持部分译文字符，请更换阅读语言") from error
    box = page.cropbox
    x0, y0, x1, y1 = item.bbox
    left = float(box.left) + x0 / 1000 * float(box.width)
    bottom = float(box.top) - y1 / 1000 * float(box.height)
    width = (x1 - x0) / 1000 * float(box.width)
    height = (y1 - y0) / 1000 * float(box.height)
    padding = min(2.0, width / 20, height / 20)
    size, lines = _layout(item.text, width - 2 * padding, height - 2 * padding)
    rect = f"{left:.6f} {bottom:.6f} {width:.6f} {height:.6f} re"
    commands = [
        "q /Opaque gs",
        f"{rect} W n",
        f"1 g {rect} f",
        "0 g",
        "BT",
        f"/CJK {size:.8f} Tf",
        f"{size * 1.2:.8f} TL",
        f"1 0 0 1 {left + padding:.6f} {bottom + height - padding - size:.6f} Tm",
    ]
    for line in lines:
        commands.append(f"<{line.encode('utf-16-be').hex()}> Tj T*")
    return "\n".join([*commands, "ET Q"])


def _overlay(page: PageObject, items: Sequence[PdfOverlay]) -> PageObject:
    overlay = PageObject.create_blank_page(width=page.mediabox.width, height=page.mediabox.height)
    overlay.mediabox = page.mediabox
    overlay.cropbox = page.mediabox
    opaque = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/ExtGState"),
            NameObject("/ca"): NumberObject(1),
            NameObject("/CA"): NumberObject(1),
            NameObject("/BM"): NameObject("/Normal"),
        }
    )
    overlay[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/CJK"): _font()}),
            NameObject("/ExtGState"): DictionaryObject({NameObject("/Opaque"): opaque}),
        }
    )
    stream = DecodedStreamObject()
    stream.set_data("\n".join(_operators(page, item) for item in items).encode("ascii"))
    overlay[NameObject("/Contents")] = stream
    return overlay


class VectorTranslatedPdfRenderer:
    version = "vector-translated-pdf-2"

    def page_count(self, source: bytes) -> int:
        try:
            return len(PdfReader(io.BytesIO(source)).pages)
        except Exception as error:
            raise InvalidRequest("原始 PDF 无法读取，不能导出译文") from error

    def render(
        self, source: bytes, overlays: Sequence[PdfOverlay], mode: PdfMode, fingerprint: str = ""
    ) -> bytes:
        try:
            reader = PdfReader(io.BytesIO(source))
            writer = PdfWriter()
            writer.add_metadata({"/LitGleanerExport": fingerprint})
            for index, original in enumerate(reader.pages):
                if mode == "bilingual":
                    writer.add_page(original)
                    writer.reset_translation(reader)
                translated = writer.add_page(original)
                items = [item for item in overlays if item.page == index]
                if items:
                    translated.merge_page(_overlay(translated, items))
            output = io.BytesIO()
            writer.write(output)
            return output.getvalue()
        except InvalidRequest:
            raise
        except Exception as error:
            raise InvalidRequest("译文 PDF 无法生成，请检查原始 PDF 和译文坐标") from error
