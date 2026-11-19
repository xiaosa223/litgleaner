from dataclasses import replace

import pytest
from fastapi.testclient import TestClient

from litgleaner.adapters.fakes.fulltext import FakeFullText
from litgleaner.adapters.fakes.parser import FakeStructuredParser
from litgleaner.application import inbox, reader
from litgleaner.application.documents import load_document, pdf_key, structured_key
from litgleaner.application.stages.fulltext import AcquireStage, ParseStage
from litgleaner.domain.errors import PermanentError, TransientError
from litgleaner.ports.fulltext import FullText
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.e2e.conftest import paper
from tests.helpers.pdf import make_pdf

_HTML = (
    b"<article><h1>Paper title</h1><h2>Abstract</h2>"
    b"<p>The full text explains a method.</p></article>"
)


def _inbox(harness, title):
    record = paper(title, 5)
    harness.write_papers([record])
    item = inbox.add_identifier(harness.ctx, record["doi"])
    assert item.paper_id
    return item.paper_id


def test_structured_only_reaches_reader_and_extraction_without_pdf_parser(harness):
    paper_id = _inbox(harness, "NoPDF structured")
    ctx = harness.ctx = replace(harness.ctx, fulltext=(FakeFullText((_HTML, "html")),))
    harness.run()
    state = ctx.store.papers.get_fulltext(paper_id)
    assert (
        state.status == "parsed"
        and not state.pdf_sha256
        and state.source_provider == "fake_fulltext"
    )
    assert ctx.blobs.get(structured_key(state.source_sha256, state.source_format)) == _HTML
    assert ctx.parser.calls == 0 and ctx.store.papers.get_extraction(paper_id) is not None
    view = reader.paper_view(ctx, paper_id)
    assert not view.has_pdf and view.has_document and view.source_format == "html"


def test_both_tracks_persist_and_structured_parse_uses_pdf_for_alignment(harness):
    paper_id = _inbox(harness, "Dual track")
    pdf = make_pdf([["Paper title", "Abstract"], ["The full text explains a method."]])

    class Provider(FakeFullText):
        def fetch(self, request):
            return FullText(pdf, "user_supplied", "local")

    ctx = replace(harness.ctx, fulltext=(Provider((_HTML, "html")),))
    payload = {"paper_id": paper_id}
    AcquireStage().process(ctx, payload)
    state = ctx.store.papers.get_fulltext(paper_id)
    (job,) = ParseStage().plan(ctx)
    assert state.source_sha256 in job.key and "academic_html@v1" in job.key
    assert state.pdf_sha256 in job.key and ctx.blobs.get(pdf_key(state.pdf_sha256)) == pdf
    assert (state.provider, state.license_basis, state.source_provider) == (
        "local",
        "user_supplied",
        "fake_fulltext",
    )
    ParseStage().process(ctx, payload)
    parsed = ctx.store.papers.get_fulltext(paper_id)
    paragraph = load_document(ctx, parsed.doc_key).blocks[-1]
    assert paragraph.page == 1 and paragraph.bbox and ctx.parser.calls == 0
    view = reader.paper_view(ctx, paper_id)
    assert view.has_pdf and view.source_format == "html"


@pytest.mark.parametrize("case", ["permanent", "empty", "transient", "no_pdf"])
def test_structured_parse_fallback_only_for_permanent_or_empty_results(harness, case):
    paper_id = _inbox(harness, "NoPDF test" if case == "no_pdf" else "Test")
    parser = FakeStructuredParser()
    if case in {"permanent", "no_pdf"}:
        parser.fail_next.append(PermanentError("bad markup"))
    elif case == "transient":
        parser.fail_next.append(TransientError("retry markup"))
    content = b"" if case == "empty" else _HTML
    ctx = replace(
        harness.ctx,
        fulltext=(FakeFullText((content, "html")),),
        structured_parsers={"html": parser},
    )
    payload = {"paper_id": paper_id}
    AcquireStage().process(ctx, payload)
    if case in {"transient", "no_pdf"}:
        with pytest.raises(TransientError if case == "transient" else PermanentError):
            ParseStage().process(ctx, payload)
        assert ctx.parser.calls == 0
    else:
        ParseStage().process(ctx, payload)
        state = ctx.store.papers.get_fulltext(paper_id)
        assert ctx.parser.calls == 1 and state.status == "parsed" and state.source_format == "html"
        app = create_app(ctx, LocalSecurity(48153, launch_token="structured-test"), None)
        with TestClient(app, base_url="http://127.0.0.1:48153") as client:
            client.get("/launch", params={"token": "structured-test"})
            response = client.get(f"/api/papers/{paper_id}")
            assert response.status_code == 200
            body = response.json()
            assert body["has_document"] and body["source_format"] is None
    assert len(parser.calls) == 1 and (parser.calls[0][2] is None) == (case == "no_pdf")


@pytest.mark.parametrize("mode", ["pdf", "structured", "neither"])
def test_acquire_keeps_successful_track_and_only_retries_when_both_fail(harness, mode):
    paper_id = _inbox(harness, "Test")

    class Provider(FakeFullText):
        def fetch(self, request):
            if mode != "pdf":
                raise TransientError("PDF failed")
            return super().fetch(request)

        def fetch_structured(self, request):
            if mode != "structured":
                raise TransientError("structured failed")
            return super().fetch_structured(request)

    ctx = replace(harness.ctx, fulltext=(Provider((_HTML, "html")),))
    payload = {"paper_id": paper_id}
    if mode == "neither":
        with pytest.raises(TransientError):
            AcquireStage().process(ctx, payload)
        assert ctx.store.papers.get_fulltext(paper_id) is None
    else:
        AcquireStage().process(ctx, payload)
        state = ctx.store.papers.get_fulltext(paper_id)
        assert state.status == "available"
        assert bool(state.pdf_sha256) == (mode == "pdf")
        assert bool(state.source_sha256) == (mode == "structured")
        AcquireStage().process(replace(ctx, fulltext=()), payload)
        assert ctx.store.papers.get_fulltext(paper_id) == state


def test_attach_pdf_to_structured_paper_keeps_existing_document_until_aligned(harness):
    paper_id = _inbox(harness, "NoPDF structured")
    ctx = replace(harness.ctx, fulltext=(FakeFullText((_HTML, "html")),))
    payload = {"paper_id": paper_id}
    AcquireStage().process(ctx, payload)
    ParseStage().process(ctx, payload)
    before = ctx.store.papers.get_fulltext(paper_id)
    pdf = make_pdf([["Paper title", "Abstract"], ["The full text explains a method."]])
    inbox.add_pdf(ctx, "anonymous.pdf", pdf, None, paper_id=paper_id)
    after = ctx.store.papers.get_fulltext(paper_id)
    assert after.doc_key == before.doc_key and after.source_sha256 == before.source_sha256
    assert reader.paper_view(ctx, paper_id).source_format == "html"
    assert list(ParseStage().plan(ctx))
    ParseStage().process(ctx, payload)
    assert reader.paper_view(ctx, paper_id).has_document
    assert reader.paper_view(ctx, paper_id).source_format == "html"
    aligned = ctx.store.papers.get_fulltext(paper_id)
    assert aligned.doc_key != before.doc_key and aligned.source_provider == before.source_provider
    assert load_document(ctx, aligned.doc_key).blocks[-1].page == 1
