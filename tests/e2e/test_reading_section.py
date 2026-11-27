from dataclasses import replace
from unittest.mock import patch

import pytest

from litgleaner.application import reader
from litgleaner.application.documents import load_document, save_document
from litgleaner.domain.document import Block
from tests.e2e.conftest import paper


@pytest.fixture(params=[1, 5], ids=["unrecommended", "recommended"])
def section_paper(harness, request):
    harness.write_papers([paper("Top Paper", request.param)])
    assert harness.run().ok
    (paper_id,) = harness.ctx.store.papers.papers_with_fulltext_status("parsed")
    state = harness.ctx.store.papers.get_fulltext(paper_id)
    document = load_document(harness.ctx, state.doc_key)
    blocks = (
        Block("heading", " Introduction ", 1),
        Block("text", "Not a heading", 2),
        Block("heading", "Methods", 3),
        Block("heading", " Details ", 3),
        Block("heading", "  ", 4),
        Block("heading", "Results", 5),
    )
    key, _ = save_document(harness.ctx, replace(document, blocks=blocks))
    harness.ctx.store.papers.save_fulltext(replace(state, doc_key=key), harness.ctx.now_iso())
    return paper_id


@pytest.mark.parametrize("page, expected", [(0, None), (1, "Introduction"), (4, "Details")])
def test_reading_section_uses_latest_nonempty_heading(harness, section_paper, page, expected):
    reader.set_reading_state(harness.ctx, section_paper, "reading", {"page": page})
    assert reader.inbox(harness.ctx).reading[0].current_section == expected


@pytest.mark.parametrize("missing", ["fulltext", "doc_key", "blob", "page", "heading"])
def test_reading_section_can_be_unavailable(harness, section_paper, missing):
    state = harness.ctx.store.papers.get_fulltext(section_paper)
    if missing == "doc_key":
        harness.ctx.store.papers.save_fulltext(replace(state, doc_key=None), harness.ctx.now_iso())
    if missing == "blob":
        harness.ctx.blobs.delete(state.doc_key)
    if missing == "heading":
        document = load_document(harness.ctx, state.doc_key)
        save_document(harness.ctx, replace(document, blocks=(Block("text", "Body", 1),)))
    position = None if missing == "page" else {"page": 3}
    reader.set_reading_state(harness.ctx, section_paper, "reading", position)
    if missing == "fulltext":
        with patch.object(type(harness.ctx.store.papers), "get_fulltext", return_value=None):
            assert reader.inbox(harness.ctx).reading[0].current_section is None
    else:
        assert reader.inbox(harness.ctx).reading[0].current_section is None


@pytest.mark.parametrize("status", ["queued", "read"])
def test_nonreading_items_do_not_load_documents(harness, section_paper, status):
    reader.set_reading_state(harness.ctx, section_paper, status, {"page": 3})
    with patch("litgleaner.application.reader_position.load_document") as load:
        reader.inbox(harness.ctx)
        reader.library_item(harness.ctx, section_paper, None, None)
    load.assert_not_called()


def test_library_does_not_load_document_even_when_reading(harness, section_paper):
    reader.set_reading_state(harness.ctx, section_paper, "reading", {"page": 3})
    with patch("litgleaner.application.reader_position.load_document") as load:
        assert reader.library_item(harness.ctx, section_paper, None, None).current_section is None
    load.assert_not_called()
