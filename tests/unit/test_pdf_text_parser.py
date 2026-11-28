"""直接从 PDF 文字层提取：作为对照组，也是 MinerU 不可用时的降级方案。"""

import pytest
from tests.helpers.pdf import make_pdf

import litgleaner.adapters.parsers.pdf_text as module
from litgleaner.adapters.parsers.pdf_layout import _font_widths
from litgleaner.adapters.parsers.pdf_text import PdfTextParser
from litgleaner.domain.chunker import ChunkerConfig, chunk_document
from litgleaner.domain.errors import PermanentError

LONG = "This sentence is long enough to look like a normal line of body text in a paper."
INDENTED = "Next paragraph starts here with an indent and keeps going on to"


def parse(pages):
    return PdfTextParser().parse(make_pdf(pages), "c" * 64).document


def test_extracts_headings_paragraphs_and_pages():
    document = parse(
        [
            [
                "Abstract-We study things and report results here.",
                "I. INTRODUCTION",
                LONG,
                LONG,
                "End.",
            ],
            [
                "II. CONCLUSION",
                LONG,
                "We found it works.",
                "REFERENCES",
                "[1] A. Author, Title, 2020.",
            ],
        ]
    )
    headings = [b.text for b in document.blocks if b.kind == "heading"]
    assert headings == ["I. INTRODUCTION", "II. CONCLUSION", "REFERENCES"]
    assert {b.page for b in document.blocks} == {0, 1}
    assert document.parser_id == "pdf_text@pypdf-layout-2"
    result = chunk_document(document, ChunkerConfig())
    types = {c.section_type for c in result.chunks}
    assert {"abstract", "introduction", "conclusion"} <= types
    assert result.references == ("[1] A. Author, Title, 2020.",)


def test_joins_hyphenated_line_breaks():
    document = parse([["1. Conclusion", "The experi-", "ment works well in practice."]])
    text = " ".join(b.text for b in document.blocks if b.kind == "text")
    assert "experiment works" in text


def test_sentence_heading_is_not_mistaken_for_section():
    document = parse([["1. Introduction", "2. We then describe the method in detail here."]])
    assert [b.text for b in document.blocks if b.kind == "heading"] == ["1. Introduction"]


def test_scanned_pdf_without_text_is_degraded():
    document = parse([[]])
    assert document.quality == "degraded"


def test_corrupt_pdf_is_permanent_error():
    with pytest.raises(PermanentError):
        PdfTextParser().parse(b"%PDF-1.4 not really", "c" * 64)


def test_raw_is_none_because_input_pdf_is_already_stored():
    result = PdfTextParser().parse(make_pdf([["1. Conclusion", LONG]]), "c" * 64)
    assert result.raw is None


def test_run_in_abstract_starts_new_block_even_after_title_lines():
    title = ["Early Detection Of Things", "Author One, Author Two"]
    document = parse([[*title, "Abstract-We detect things.", LONG]])
    texts = [b.text for b in document.blocks if b.kind == "text"]
    assert any(text.startswith("Abstract-We detect things.") for text in texts)


def test_page_headers_and_years_are_not_headings():
    header = "2262 Journal of Computer Research 2024, 61(9)"
    document = parse([[header, "2003. In recent years, more things", "1 Introduction", LONG]])
    assert [b.text for b in document.blocks if b.kind == "heading"] == ["1 Introduction"]


def test_any_reader_crash_is_permanent(monkeypatch):
    def explode(*_args, **_kwargs):
        raise RecursionError("hostile pdf")

    monkeypatch.setattr(module, "PdfReader", explode)
    with pytest.raises(PermanentError, match="RecursionError"):
        PdfTextParser().parse(b"%PDF-1.4", "c" * 64)


def test_page_limit_is_enforced():
    with pytest.raises(PermanentError, match="页"):
        PdfTextParser(max_pages=1).parse(make_pdf([["a"], ["b"]]), "c" * 64)


def _close(actual: int, expected: float, tolerance: float = 3) -> bool:
    return abs(actual - expected) <= tolerance


def test_blocks_carry_page_coordinates_for_the_original_view():
    """原版视图靠块坐标放“译 / 问 / 记”和覆盖译文；坐标是 0–1000 千分比，原点在左上。"""
    document = parse([["1. Introduction", LONG, LONG, "End."]])
    heading, paragraph = document.blocks
    assert heading.bbox is not None and paragraph.bbox is not None
    hx0, hy0, _, hy1 = heading.bbox
    px0, py0, px1, py1 = paragraph.bbox
    # 第一行基线 y=760、字号 10：顶边约在基线上方 8pt
    assert _close(hx0, 72 / 612 * 1000) and _close(px0, 72 / 612 * 1000)
    assert _close(hy0, (792 - 768) / 792 * 1000)
    # 段落三行（基线 748、736、724），在标题下方
    assert py0 >= hy1 - 1
    assert _close(py0, (792 - 756) / 792 * 1000)
    assert _close(py1, (792 - 722) / 792 * 1000)
    assert 650 < px1 <= 1000


def test_lines_in_one_column_join_until_a_short_sentence_end():
    pages = [["1. Introduction", LONG, LONG, "End.", "2. Method", LONG]]
    document = parse(pages)
    assert [(b.kind, b.text) for b in document.blocks] == [
        ("heading", "1. Introduction"),
        ("text", f"{LONG} {LONG} End."),
        ("heading", "2. Method"),
        ("text", LONG),
    ]


def test_right_column_paragraph_is_placed_in_the_right_column():
    document = parse([[("1. Results", 320, 700), LONG]])
    heading, paragraph = document.blocks
    assert heading.bbox is not None and paragraph.bbox is not None
    assert _close(paragraph.bbox[0], 320 / 612 * 1000)


def test_rotated_pages_have_no_coordinates():
    document = PdfTextParser().parse(make_pdf([["1. Conclusion", LONG]], rotate=90), "c" * 64)
    assert document.document.blocks
    assert all(block.bbox is None for block in document.document.blocks)


def test_character_widths_come_from_the_font_width_table():
    width = _font_widths({"/Widths": [500, 600], "/FirstChar": 65})
    assert (width("A"), width("B")) == (0.5, 0.6)
    assert width("z") == pytest.approx(0.55)  # 表外的字按平均字宽


@pytest.mark.parametrize("font", [{}, {"/Widths": "broken"}, {"/Widths": [0, 0]}])
def test_missing_or_broken_width_table_falls_back_to_estimates(font):
    width = _font_widths(font)
    assert (width("a"), width("中")) == (0.5, 1.0)


def test_text_drawn_far_off_the_page_gets_no_coordinates():
    """页面外的文字（常见于隐藏文字）不能被夹到页边上，变成看似合理的错框。"""
    document = parse([[("1. Results", 5000, 700), ("2. Method", 0, 0, 1e6)]])
    assert [b.text for b in document.blocks] == ["1. Results", "2. Method"]
    assert all(block.bbox is None for block in document.blocks)


def test_running_header_and_footer_are_dropped_like_mineru_page_furniture():
    header = ("IEEE TRANSACTIONS ON THINGS, VOL. 1 12", 72, 760)
    footer = ("Authorized licensed use limited to: Some Library.", 72, 16)
    document = parse([[header, ("1. Results", 72, 690), LONG, "End.", footer]])
    texts = [b.text for b in document.blocks]
    assert texts == ["1. Results", f"{LONG} End."]


def test_line_jumping_to_the_next_column_starts_a_new_block():
    left = [(LONG, 72, 110), LONG, LONG]
    document = parse([[*left, (LONG, 320, 760), "Done."]])
    first, second = document.blocks
    assert first.bbox is not None and second.bbox is not None
    assert _close(first.bbox[0], 72 / 612 * 1000) and first.bbox[1] > 800
    assert _close(second.bbox[0], 320 / 612 * 1000) and second.bbox[1] < 60


def test_indented_line_after_a_sentence_end_starts_a_new_paragraph():
    document = parse([[("1. Method", 72, 700), LONG, LONG, (INDENTED, 84, 664), LONG]])
    texts = [b.text for b in document.blocks if b.kind == "text"]
    assert texts == [f"{LONG} {LONG}", f"{INDENTED} {LONG}"]


def test_vertical_gap_starts_a_new_block():
    document = parse(
        [
            [
                ("1. Method", 72, 700),
                LONG,
                ("Received 30 March 2025 and accepted later on", 72, 640),
                LONG,
            ]
        ]
    )
    texts = [b.text for b in document.blocks if b.kind == "text"]
    assert texts == [LONG, f"Received 30 March 2025 and accepted later on {LONG}"]


def test_display_equation_lines_become_one_equation_block():
    document = parse(
        [
            [
                ("1. Method", 72, 700),
                LONG,
                ("T =", 200, 660),
                ("1-e, if i = j (2)", 240, 668),
                (LONG, 72, 640),
            ]
        ]
    )
    kinds = [(b.kind, b.text) for b in document.blocks]
    assert kinds == [
        ("heading", "1. Method"),
        ("text", LONG),
        ("equation", "T = 1-e, if i = j (2)"),
        ("text", LONG),
    ]
    equation = document.blocks[2]
    assert equation.bbox is not None and _close(equation.bbox[0], 200 / 612 * 1000)


def test_drop_cap_letter_stays_in_the_paragraph():
    document = parse(
        [
            [
                ("1. Introduction", 72, 700),
                ("A", 72, 680, 3),
                ("S A vital tool of the things we study here", 100, 688),
                LONG,
            ]
        ]
    )
    texts = [b.text for b in document.blocks if b.kind == "text"]
    assert texts == [f"A S A vital tool of the things we study here {LONG}"]


def test_small_print_at_the_bottom_moves_after_the_page_body():
    """首页脚注夹在左栏和右栏之间会打断跨栏续写的段落，放到本页正文之后。"""
    note = ("Received 30 March 2025; revised 26 May 2025 and accepted.", 72, 200, 0.8)
    document = parse(
        [
            [
                ("1. Introduction", 72, 700),
                "Vital tools of the things are driving",
                note,
                ("the development of the economy.", 320, 700),
            ]
        ]
    )
    texts = [b.text for b in document.blocks if b.kind == "text"]
    assert texts == [
        "Vital tools of the things are driving",
        "the development of the economy.",
        note[0],
    ]


def test_short_last_word_of_a_paragraph_is_not_an_equation():
    lines = [
        ("1. Method", 72, 700),
        "This sentence wraps so that its very last word is",
        "the",
        "End.",
    ]
    document = parse([lines])
    assert [b.kind for b in document.blocks] == ["heading", "text"]


def test_page_number_near_the_page_edge_is_dropped():
    document = parse([[("1. Results", 72, 690), LONG, "End.", ("24", 300, 60)]])
    assert [b.text for b in document.blocks] == ["1. Results", f"{LONG} End."]


def test_short_condition_inside_an_equation_stays_in_the_equation():
    lines = [
        ("1. Method", 72, 700),
        LONG,
        ("T = 1-e, if i = j", 200, 660),
        ("0, otherwise.", 200, 648),
        ("(3)", 500, 654),
        (LONG, 72, 620),
    ]
    document = parse([lines])
    assert [(b.kind, b.text) for b in document.blocks][2] == (
        "equation",
        "T = 1-e, if i = j 0, otherwise. (3)",
    )
