from pypdf import PageObject
from tests.helpers.pdf import make_pdf

from litgleaner.adapters.parsers.pdf_layout import block_bbox, page_lines
from litgleaner.adapters.parsers.pdf_text import PdfTextParser


def test_wave9_disjoint_runs_in_one_extracted_line_keep_separate_coordinates(monkeypatch):
    page = PageObject.create_blank_page(width=600, height=800)

    def extract(self, *, visitor_text):
        visitor_text("Left text ", [1, 0, 0, 1, 0, 0], [1, 0, 0, 1, 60, 700], None, 10)
        visitor_text("Right text", [1, 0, 0, 1, 0, 0], [1, 0, 0, 1, 350, 500], None, 10)
        return "Left text Right text"

    monkeypatch.setattr(PageObject, "extract_text", extract)
    lines = page_lines(page)
    assert [text for text, _ in lines] == ["Left text", "Right text"]
    assert lines[0][1][0] == 100
    assert lines[1][1][0] > 500


def test_wave9_block_box_does_not_silently_drop_the_continued_column():
    boxes = [(100, 800, 400, 820), (550, 100, 900, 120)]
    assert block_bbox(boxes) == (100, 100, 900, 820)


def test_wave9_callback_mismatch_retains_every_extracted_character(monkeypatch):
    page = PageObject.create_blank_page(width=600, height=800)

    def extract(self, *, visitor_text):
        visitor_text("Some text", [1, 0, 0, 1, 0, 0], [1, 0, 0, 1, 60, 700], None, 10)
        return "Some text\nAdditional text"

    monkeypatch.setattr(PageObject, "extract_text", extract)
    assert page_lines(page) == [("Some text", None), ("Additional text", None)]


def test_wave9_partial_block_coordinates_are_not_claimed_as_complete():
    assert block_bbox([(100, 100, 400, 120), None]) is None


def test_wave9_real_pdf_disjoint_runs_become_separate_blocks():
    pdf = make_pdf(
        [
            [
                ("The left column contains this text", 60, 700),
                ("The right column contains different text", 350, 700),
            ]
        ]
    )
    blocks = PdfTextParser().parse(pdf, "a" * 64).document.blocks
    assert [block.text for block in blocks] == [
        "The left column contains this text",
        "The right column contains different text",
    ]
    assert all(block.bbox is not None for block in blocks)
    assert blocks[0].bbox[0] < blocks[1].bbox[0]
