from litgleaner.application.principle import MAX_INPUT_CHARS, render_input
from litgleaner.domain.document import Block, NormalizedDocument


def test_principle_block_input_is_bounded_and_ordered():
    doc = NormalizedDocument(
        1,
        "source",
        "parser",
        None,
        (Block("text", "开始", 1), Block("text", "字" * 40_000, 2), Block("text", "OMITTED", 3)),
        (),
        "ok",
    )
    value = render_input(doc)
    assert len(value) <= MAX_INPUT_CHARS
    assert value.startswith("[page 1] 开始\n[page 2] 字")
    assert "OMITTED" not in value
