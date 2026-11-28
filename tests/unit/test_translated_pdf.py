import io

import pytest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import (
    DecodedStreamObject,
    DictionaryObject,
    NameObject,
    NumberObject,
    RectangleObject,
)
from tests.helpers.pdf import make_pdf

from litgleaner.domain.errors import InvalidRequest
from litgleaner.infra.translated_pdf import (
    VectorTranslatedPdfRenderer,
    _layout,
    _operators,
)
from litgleaner.ports.translated_pdf import PdfOverlay


@pytest.mark.parametrize(("mode", "count"), [("translated", 2), ("bilingual", 4)])
def test_vector_overlay_clones_original_pages_and_uses_cid_font(mode, count):
    source = make_pdf([["Source page one"], ["Source page two"]])
    text = "优化方法 ABC 与实验结果"
    data = VectorTranslatedPdfRenderer().render(
        source, [PdfOverlay(0, (100, 100, 700, 300), text)], mode
    )
    reader = PdfReader(io.BytesIO(data))
    assert len(reader.pages) == count
    translated = reader.pages[1 if mode == "bilingual" else 0]
    assert text in translated.extract_text()
    assert "Source page one" in translated.extract_text()
    font = translated["/Resources"]["/Font"]["/CJK"]
    assert font["/Subtype"] == "/Type0"
    assert font["/Encoding"] == "/UniGB-UTF16-H"
    assert font["/DescendantFonts"][0]["/CIDSystemInfo"]["/Ordering"] == "GB1"
    assert b" re\nf" in translated.get_contents().get_data()
    if mode == "bilingual":
        assert reader.pages[0].extract_text().strip() == "Source page one"
        assert "/CJK" not in reader.pages[0]["/Resources"]["/Font"]
        assert "Source page two" in reader.pages[2].extract_text()
        assert "Source page two" in reader.pages[3].extract_text()


def test_vector_content_and_shifted_media_box_are_preserved():
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    page.mediabox = RectangleObject((20, 30, 620, 830))
    stream = DecodedStreamObject()
    stream.set_data(b"q 0 0 1 RG 40 40 m 500 500 l S Q")
    page[NameObject("/Contents")] = stream
    output = io.BytesIO()
    writer.write(output)
    data = VectorTranslatedPdfRenderer().render(
        output.getvalue(), [PdfOverlay(0, (100, 100, 500, 200), "中文")], "translated"
    )
    translated = PdfReader(io.BytesIO(data)).pages[0]
    content = translated.get_contents().get_data()
    assert b"40 40 m" in content and b"500 500 l" in content
    assert b"80 670 240 80 re" in content
    assert tuple(translated.mediabox) == (20, 30, 620, 830)


def test_long_text_is_wrapped_and_scaled_inside_box():
    size, lines = _layout("很长的中文 ABC " * 300, 80, 20)
    assert 0 < size < 12
    assert len(lines) * size * 1.2 <= 20
    assert all(len(line) * size <= 80 for line in lines)
    assert "".join("".join(lines).split()) == "".join(("很长的中文 ABC " * 300).split())


def test_original_image_resource_survives_bilingual_export():
    writer = PdfWriter()
    page = writer.add_blank_page(width=600, height=800)
    image = DecodedStreamObject()
    image.set_data(b"\xff\x00\x00")
    image.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Image"),
            NameObject("/Width"): NumberObject(1),
            NameObject("/Height"): NumberObject(1),
            NameObject("/BitsPerComponent"): NumberObject(8),
            NameObject("/ColorSpace"): NameObject("/DeviceRGB"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {
            NameObject("/XObject"): DictionaryObject({NameObject("/Pixel"): image}),
        }
    )
    stream = DecodedStreamObject()
    stream.set_data(b"q 10 0 0 10 50 50 cm /Pixel Do Q")
    page[NameObject("/Contents")] = stream
    output = io.BytesIO()
    writer.write(output)
    rendered = VectorTranslatedPdfRenderer().render(
        output.getvalue(), [PdfOverlay(0, (100, 100, 500, 200), "图像仍在")], "bilingual"
    )
    for cloned in PdfReader(io.BytesIO(rendered)).pages:
        assert cloned["/Resources"]["/XObject"]["/Pixel"].get_data() == b"\xff\x00\x00"
        assert b"/Pixel Do" in cloned.get_contents().get_data()


def test_invalid_pdf_has_actionable_error():
    with pytest.raises(InvalidRequest, match="原始 PDF"):
        VectorTranslatedPdfRenderer().page_count(b"not pdf")


def test_export_coordinates_use_parser_crop_box_reference():
    page = PdfWriter().add_blank_page(width=600, height=800)
    page.cropbox = RectangleObject((100, 100, 500, 700))
    operators = _operators(page, PdfOverlay(0, (0, 0, 1000, 1000), "裁剪区域"))
    assert "100.000000 100.000000 400.000000 600.000000 re" in operators


@pytest.mark.parametrize("text", ["한국어", "العربية", "हिन्दी", "😀"])
def test_unsupported_glyphs_fail_explicitly_instead_of_exporting_missing_glyphs(text):
    source = make_pdf([["Source"]])
    with pytest.raises(InvalidRequest, match="字体不支持"):
        VectorTranslatedPdfRenderer().render(
            source, [PdfOverlay(0, (100, 100, 500, 300), text)], "translated"
        )
