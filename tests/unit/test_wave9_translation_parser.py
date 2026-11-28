import pytest

from litgleaner.adapters.parsers.pdf_text import _join
from litgleaner.application.translation import translatable_indices
from litgleaner.application.translation_run import _check, _jobs, _positional
from litgleaner.domain.document import Block
from litgleaner.domain.glossary import Glossary
from litgleaner.domain.paragraphs import (
    _HYPHEN_PREFIXES,
    paragraphs,
    rejoin_hyphenated,
    slice_to_blocks,
)


def test_wave9_hyphen_prefixes_match_exact_requested_contract():
    expected = {
        "self",
        "non",
        "multi",
        "cross",
        "pre",
        "post",
        "co",
        "re",
        "sub",
        "inter",
        "intra",
        "semi",
        "anti",
        "meta",
        "zero",
        "few",
        "one",
        "two",
    }
    assert expected == _HYPHEN_PREFIXES


@pytest.mark.parametrize(
    "prefix",
    [
        "anti",
        "co",
        "cross",
        "inter",
        "intra",
        "meta",
        "multi",
        "non",
        "post",
        "pre",
        "re",
        "self",
        "semi",
        "sub",
        "few",
        "one",
        "two",
        "zero",
    ],
)
def test_wave9_semantic_prefix_survives_line_and_block_boundaries(prefix):
    assert _join([f"A {prefix}-", "supervised model."]) == f"A {prefix}-supervised model."
    blocks = (Block("text", f"A {prefix}-", 0), Block("text", "supervised model.", 1))
    (paragraph,) = paragraphs(blocks, frozenset({0, 1}))
    assert paragraph.text == f"A {prefix}-supervised model."
    parts = slice_to_blocks(paragraph, ("模型。",))
    assert parts[0].sources == (f"A {prefix}-",)
    assert parts[1].sources == ("supervised model.",)


def test_wave9_rejoined_word_has_exact_fragment_offsets():
    blocks = (Block("text", "An experi-", 0), Block("text", "ment works.", 1))
    (paragraph,) = paragraphs(blocks, frozenset({0, 1}))
    assert paragraph.text == "An experiment works."
    assert [(part.start, part.end) for part in paragraph.fragments] == [(0, 9), (9, 20)]
    parts = slice_to_blocks(paragraph, ("实验有效。",))
    assert parts[0].sources == ("An experi",)
    assert parts[1].sources == ("ment works.",)


@pytest.mark.parametrize("number", ["1.", "2.1", "IV."])
def test_wave9_heading_is_atomic_translatable_and_keeps_number(number):
    blocks = (Block("heading", f"{number} Method", 0), Block("text", "lowercase body.", 0))
    assert translatable_indices(blocks) == frozenset({0, 1})
    found = paragraphs(blocks, frozenset({0, 1}))
    assert [paragraph.indices for paragraph in found] == [(0,), (1,)]
    assert found[0].sentences == (f"{number} Method",)
    (job,) = _jobs(found[:1])
    positional = _positional(job, [f"{number} 方法"])
    assert _check(job, positional, Glossary()).sentences == (f"{number} 方法",)
    assert _check(job, {1: ["方法"]}, Glossary()).sentences == (f"{number} 方法",)


@pytest.mark.parametrize(
    "source,expected",
    [
        ("experi-\nment", "experiment"),
        ("experi\u00ad\nment", "experiment"),
        ("self\u00ad\nsupervised", "selfsupervised"),
        ("Self-\nsupervised", "Self-supervised"),
        ("state-of-the-\nart", "state-of-the-art"),
        ("Part-\nTwo", "Part-\nTwo"),
        ("x -\ny", "x -\ny"),
    ],
)
def test_wave9_pure_rejoin_preserves_non_wrapping_content(source, expected):
    assert rejoin_hyphenated(source) == expected


def test_wave9_multiple_continued_blocks_keep_fragment_sources():
    blocks = tuple(
        Block("text", text, index)
        for index, text in enumerate(["An experi-", "men-", "tal result."])
    )
    (paragraph,) = paragraphs(blocks, frozenset({0, 1, 2}))
    assert paragraph.text == "An experimental result."
    parts = slice_to_blocks(paragraph, ("实验结果。",))
    assert [part.sources for part in parts.values()] == [("An experi",), ("men",), ("tal result.",)]


@pytest.mark.parametrize(
    "head,tail,expected", [("uni", "versal", "universal"), ("full", "y", "fully")]
)
def test_wave9_unrequested_prefixes_are_ordinary_word_splits(head, tail, expected):
    assert rejoin_hyphenated(f"{head}-\n{tail}") == expected
    assert _join([f"{head}-", tail]) == expected
    blocks = (Block("text", f"{head}-", 0), Block("text", tail, 1))
    (paragraph,) = paragraphs(blocks, frozenset({0, 1}))
    assert paragraph.text == expected
    assert [(part.start, part.end) for part in paragraph.fragments] == [
        (0, len(head)),
        (len(head), len(expected)),
    ]
