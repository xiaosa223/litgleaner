import pytest

from litgleaner.application.qa_draft import extract_statement_texts


@pytest.mark.parametrize("malformed", [r"bad\q", r"bad\u12zz", "bad\tcontrol"])
def test_malformed_closed_json_string_does_not_break_draft_extraction(malformed):
    source = '{"statements":[{"text":"' + malformed + '"},{"text":"valid"}]}'
    assert extract_statement_texts(source) == ["", "valid"]
