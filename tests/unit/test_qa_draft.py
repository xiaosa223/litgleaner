import json

import pytest

from litgleaner.application.qa_draft import extract_statement_texts


@pytest.mark.parametrize(
    "partial,expected",
    [
        ("", []),
        ('{"statements":', []),
        ('{"statements":[{"te', []),
        ('{"statements":[{"text":', []),
        ('{"statements":[{"text":"', [""]),
        ('{"statements":[{"text":"hello', ["hello"]),
        ('{"statements":[{"text":"hello"},{"text":"second', ["hello", "second"]),
        ('{"text":"root","statements":[{"citations":[{"text":"fake"}],"text":"real', ["real"]),
        ('{"statements":[{"text":"a\\nquoted \\"word\\" and \\', ['a\nquoted "word" and ']),
        ('{"statements":[{"text":"\\u4f60\\u59', ["你"]),
        ('{"statements":[{"text":"\\uD83D\\uDE42', ["🙂"]),
        ('{"statements":[{"text":"\\uD83D', [""]),
    ],
)
def test_truncated_statements(partial, expected):
    assert extract_statement_texts(partial) == expected


def test_every_cut_preserves_already_decoded_text_without_exposing_citations():
    encoded = json.dumps(
        {"statements": [{"text": 'quote "hello"\n你🙂', "citations": [{"text": "hidden"}]}]}
    )
    expected = 'quote "hello"\n你🙂'
    for length in range(len(encoded) + 1):
        found = extract_statement_texts(encoded[:length])
        assert found == [] or (len(found) == 1 and expected.startswith(found[0]))
    assert extract_statement_texts(encoded) == [expected]


@pytest.mark.parametrize("text", ["literal \\u59", "backslash \\", 'a\\"b', "\t\b\f\r", "𠮷é🙂"])
def test_every_escape_cut_is_a_valid_text_prefix(text):
    encoded = json.dumps({"statements": [{"text": text}]})
    for length in range(len(encoded) + 1):
        found = extract_statement_texts(encoded[:length])
        assert found == [] or text.startswith(found[0])
    assert extract_statement_texts(encoded) == [text]
