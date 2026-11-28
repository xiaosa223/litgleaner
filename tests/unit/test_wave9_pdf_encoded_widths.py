import io

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
)

from litgleaner.adapters.parsers.pdf_layout import _font_widths, page_lines
from litgleaner.adapters.parsers.pdf_text import PdfTextParser


def _differences_pdf(glyph="/W", *, ambiguous=False):
    differences = ArrayObject([NumberObject(65), NameObject(glyph)])
    if not ambiguous:
        differences.extend([NumberObject(87), NameObject("/V")])
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
            NameObject("/FirstChar"): NumberObject(65),
            NameObject("/LastChar"): NumberObject(87),
            NameObject("/Widths"): ArrayObject([NumberObject(944), *[NumberObject(200)] * 22]),
            NameObject("/Encoding"): DictionaryObject(
                {
                    NameObject("/BaseEncoding"): NameObject("/WinAnsiEncoding"),
                    NameObject("/Differences"): differences,
                }
            ),
        }
    )
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font}),
        }
    )
    contents = DecodedStreamObject()
    contents.set_data(b"BT /F1 10 Tf 60 700 Td (AAAA) Tj ET")
    page[NameObject("/Contents")] = contents
    output = io.BytesIO()
    writer.write(output)
    return output.getvalue()


def test_wave9_differences_maps_encoded_width_to_extracted_unicode():
    pdf = _differences_pdf()
    page = PdfReader(io.BytesIO(pdf)).pages[0]
    font = page["/Resources"]["/Font"]["/F1"]
    assert _font_widths(font)("W") == pytest.approx(0.944)
    ((text, bbox),) = page_lines(page)
    assert text == "WWWW"
    assert bbox is not None
    assert bbox[0] == 100
    assert bbox[2] == pytest.approx((60 + 4 * 9.44) / 600 * 1000)
    (block,) = PdfTextParser().parse(pdf, "a" * 64).document.blocks
    assert block.text == "WWWW"
    assert block.bbox is not None
    assert block.bbox[2] == 163


def test_wave9_multichar_encoding_keeps_text_without_claiming_coordinates():
    pdf = _differences_pdf("/A_B")
    page = PdfReader(io.BytesIO(pdf)).pages[0]
    ((text, bbox),) = page_lines(page)
    assert text == "/A_B" * 4
    assert bbox is None
    (block,) = PdfTextParser().parse(pdf, "a" * 64).document.blocks
    assert block.text == text
    assert block.bbox is None


def test_wave9_ambiguous_decoded_width_keeps_text_without_coordinates():
    pdf = _differences_pdf(ambiguous=True)
    page = PdfReader(io.BytesIO(pdf)).pages[0]
    assert page_lines(page) == [("WWWW", None)]
    (block,) = PdfTextParser().parse(pdf, "a" * 64).document.blocks
    assert block.text == "WWWW"
    assert block.bbox is None
