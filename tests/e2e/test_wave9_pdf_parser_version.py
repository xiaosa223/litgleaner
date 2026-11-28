from dataclasses import replace

import pytest

from litgleaner.adapters.parsers.pdf_text import PdfTextParser
from litgleaner.application import reparse
from litgleaner.application.documents import load_document, save_document, save_input
from litgleaner.application.stages.discover import resolve_record
from litgleaner.domain.paper import SourceRecord
from litgleaner.ports.fulltext import FullText
from litgleaner.ports.store import FullTextState
from tests.helpers.pdf import make_pdf

LEGACY_PARSER_ID = "pdf_text@pypdf-layout"


@pytest.fixture
def legacy_pdf_document(harness):
    harness.ctx = replace(harness.ctx, parser=PdfTextParser())
    ctx = harness.ctx
    paper_id = resolve_record(ctx.store.papers, SourceRecord(title="Wave9 PDF"), ctx.now_iso())
    pdf = make_pdf([["1. Method", "A one-", "shot model works well."]])
    artifact = save_input(ctx, FullText(pdf, "user_supplied", "test"))
    document = ctx.parser.parse(pdf, artifact.sha256).document
    old_key, _ = save_document(ctx, replace(document, parser_id=LEGACY_PARSER_ID))
    new_key, _ = save_document(ctx, document)
    ctx.store.papers.save_fulltext(
        FullTextState(
            paper_id,
            "parsed",
            pdf_sha256=artifact.sha256,
            doc_key=old_key,
        ),
        ctx.now_iso(),
    )
    return paper_id, old_key, new_key


def test_wave9_pdf_parser_version_changes_persisted_document_key(harness, legacy_pdf_document):
    _, old_key, new_key = legacy_pdf_document
    assert old_key != new_key
    assert load_document(harness.ctx, old_key).parser_id == LEGACY_PARSER_ID
    assert load_document(harness.ctx, new_key).parser_id == "pdf_text@pypdf-layout-2"


def test_wave9_outdated_finds_legacy_pdf_and_reparse_uses_new_key(harness, legacy_pdf_document):
    paper_id, old_key, new_key = legacy_pdf_document
    preview = reparse.outdated(harness.ctx)
    assert preview == [reparse.ReparseItem(paper_id, old_key)]
    calls = harness.llm_calls()
    assert reparse.queue(harness.ctx, preview) == preview
    assert harness.run(only="parse").ok
    assert harness.ctx.store.papers.get_fulltext(paper_id).doc_key == new_key
    assert reparse.outdated(harness.ctx) == []
    assert harness.llm_calls() == calls
