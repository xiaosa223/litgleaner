import pytest

from litgleaner.application import translation
from litgleaner.application.documents import save_document
from litgleaner.application.stages.discover import resolve_record
from litgleaner.domain.document import Block, NormalizedDocument
from litgleaner.domain.paper import SourceRecord
from litgleaner.ports.store import FullTextState


@pytest.mark.parametrize("number", ["1.", "2.1", "IV."])
@pytest.mark.parametrize("output", ["方法", "1. 方法", "[[1]] 方法"])
def test_wave9_heading_stream_cache_and_body_boundary(harness, number, output):
    paper_id = resolve_record(
        harness.ctx.store.papers, SourceRecord(title="Wave9 headings"), harness.ctx.now_iso()
    )
    document = NormalizedDocument(
        1,
        "a" * 64,
        "test",
        None,
        (
            Block("heading", f"{number} Method", 0),
            Block("text", "lowercase body continues.", 0),
        ),
        (),
        "ok",
    )
    key, _ = save_document(harness.ctx, document)
    harness.ctx.store.papers.save_fulltext(
        FullTextState(paper_id, "parsed", doc_key=key), harness.ctx.now_iso()
    )
    harness.llm.text_overrides["translate"] = output
    events = list(translation.translate_block(harness.ctx, paper_id, 0))
    results = [event for event in events if isinstance(event, translation.BlockTranslation)]
    assert len(results) == 1
    assert results[0].index == 0
    assert results[0].verified
    assert results[0].sources == (f"{number} Method",)
    assert results[0].sentences == (f"{number} 方法",)
    assert translation.cached_translations(harness.ctx, paper_id)[0].sentences == (
        f"{number} 方法",
    )
    assert "lowercase body" not in harness.llm.text_calls[-1].user
