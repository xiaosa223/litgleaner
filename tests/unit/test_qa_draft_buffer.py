from litgleaner.application.qa_draft import DraftBuffer


def test_draft_buffer_publishes_first_text_and_throttles_followups():
    buffer = DraftBuffer()
    assert buffer.push('{"statements":[{"text":"one', 1) == "one"
    assert buffer.push(" two", 1.1) is None
    assert buffer.push(" three", 1.21) == "one two three"
    assert buffer.flush() is None


def test_draft_buffer_character_limit_and_last_flush():
    buffer = DraftBuffer()
    assert buffer.push('{"statements":[{"text":"a', 1) == "a"
    assert buffer.push("x" * 400, 1.01) == "a" + "x" * 400
    assert buffer.push("last", 1.02) is None
    assert buffer.flush() == "a" + "x" * 400 + "last"
    assert buffer.flush() is None


def test_draft_buffer_ignores_non_statement_delta():
    buffer = DraftBuffer()
    assert buffer.push('{"unknown":"not a draft', 1) is None
    assert buffer.flush() is None
