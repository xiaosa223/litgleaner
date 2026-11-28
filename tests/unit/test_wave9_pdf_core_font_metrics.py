import io
import math

import pytest
from pypdf import PdfReader
from pypdf.generic import DictionaryObject, NameObject
from tests.helpers.pdf import make_pdf

from litgleaner.adapters.parsers.pdf_layout import _font_widths, block_bbox, page_lines
from litgleaner.adapters.parsers.pdf_text import PdfTextParser


def test_wave9_helvetica_without_widths_uses_afm_metrics():
    font = DictionaryObject(
        {
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    width = _font_widths(font)
    afm_widths = (556, 278, 278, 833, 667, 611, 722, 778, 722)
    assert sum(width(char) for char in "1. METHOD") == pytest.approx(sum(afm_widths) / 1000)


@pytest.mark.parametrize("scale", [1, 1.2, 2])
def test_wave9_real_helvetica_heading_bbox_covers_every_character(scale):
    pdf = make_pdf([[("1. METHOD", 72, 700, scale)]])
    page = PdfReader(io.BytesIO(pdf)).pages[0]
    ((_, line_bbox),) = page_lines(page)
    afm_width = sum((556, 278, 278, 833, 667, 611, 722, 778, 722)) / 1000 * 10 * scale
    expected_right = (72 + afm_width) / 612 * 1000
    assert line_bbox is not None
    assert line_bbox[2] == pytest.approx(expected_right)
    (heading,) = PdfTextParser().parse(pdf, "a" * 64).document.blocks
    assert heading.kind == "heading"
    assert heading.bbox is not None
    assert heading.bbox[0] <= 72 / 612 * 1000
    assert heading.bbox[2] == math.ceil(expected_right)


def test_wave9_helvetica_heading_width_respects_nonzero_cropbox():
    page = PdfReader(io.BytesIO(make_pdf([[("1. METHOD", 72, 720, 2)]]))).pages[0]
    page.cropbox.lower_left = (50, 50)
    page.cropbox.upper_right = (560, 760)
    ((_, bbox),) = page_lines(page)
    assert bbox is not None
    assert bbox[2] == pytest.approx((72 + 108.9 - 50) / 510 * 1000)
    assert block_bbox([bbox]) == (43, 33, 257, 62)
