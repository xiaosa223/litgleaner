import hashlib
import io
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from litgleaner.application.codec import compress_json
from litgleaner.application.documents import document_key, load_document
from litgleaner.application.translated_pdf import export_pdf
from litgleaner.domain.document import Block, NormalizedDocument
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.hashing import stable_hash
from litgleaner.infra.translated_pdf import VectorTranslatedPdfRenderer
from litgleaner.ports.store import Artifact, FullTextState
from litgleaner.ports.translations import TranslationKey
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.e2e.conftest import Harness, paper
from tests.helpers.pdf import make_pdf


@pytest.fixture
def translated_paper(harness: Harness):
    harness.write_papers([paper("Export Paper", 5)])
    harness.run()
    (paper_id,) = harness.ctx.store.judgments.papers_with_scores()
    source = make_pdf([["Source one"], ["Source two"]])
    digest = hashlib.sha256(source).hexdigest()
    key = f"pdf/custom/{digest}.pdf"
    doc_key = document_key(digest, "test")
    blocks = (
        Block("text", "We study optimization.", 0, (100, 100, 800, 250)),
        Block("text", "Results are promising.", 1, (100, 100, 800, 250)),
        Block("text", "Missing coordinates.", 1),
        Block("text", "Invalid page.", 10, (0, 0, 100, 100)),
        Block("text", "Invalid bounds.", 1, (-1, 0, 100, 100)),
    )
    document = NormalizedDocument(1, digest, "test", None, blocks, (), "ok")
    ctx = harness.ctx
    ctx.blobs.put(key, source)
    ctx.blobs.put(doc_key, compress_json(document.to_dict()))
    with ctx.store.atomic():
        ctx.store.papers.add_artifact(
            Artifact(digest, "pdf", key, len(source), "test", "subscribed"), ctx.now_iso()
        )
        ctx.store.papers.save_fulltext(
            FullTextState(paper_id, "parsed", digest, doc_key, "test", "subscribed"), ctx.now_iso()
        )
        for index, block in enumerate(blocks):
            translation = TranslationKey("block", stable_hash(block.text), "zh-CN", "test", "test")
            ctx.store.translations.put(
                translation, (f"译文{index}。",), "test", paper_id, ctx.now_iso()
            )
    return harness, paper_id


@pytest.mark.parametrize(("mode", "count"), [("translated", 2), ("bilingual", 4)])
def test_export_uses_real_storage_and_cache_without_model_calls(
    translated_paper, monkeypatch, mode, count
):
    harness, paper_id = translated_paper
    ctx = harness.ctx
    renderer = VectorTranslatedPdfRenderer()
    calls = harness.llm_calls()
    result = export_pdf(ctx, paper_id, mode, renderer)
    content = ctx.blobs.get(result.blob_key)
    assert result.pages == count and result.translated_blocks == 2
    assert result.bytes == len(content)
    assert len(PdfReader(io.BytesIO(content)).pages) == count
    artifact = ctx.store.papers.get_artifact(hashlib.sha256(content).hexdigest(), "translated_pdf")
    assert artifact and artifact.license_basis == "subscribed"
    assert artifact.blob_key == result.blob_key
    assert ctx.store.stats()["artifact_translated_pdf"] == 1
    monkeypatch.setattr(renderer, "render", lambda *args: pytest.fail("cache missed"))
    assert export_pdf(ctx, paper_id, mode, renderer) == result
    assert harness.llm_calls() == calls


def test_changed_translation_invalidates_export(translated_paper):
    harness, paper_id = translated_paper
    ctx = harness.ctx
    renderer = VectorTranslatedPdfRenderer()
    before = export_pdf(ctx, paper_id, "translated", renderer)
    harness.clock.advance(seconds=1)
    key = TranslationKey("block", stable_hash("We study optimization."), "zh-CN", "test", "new")
    ctx.store.translations.put(key, ("新的译文。",), "test", paper_id, ctx.now_iso())
    after = export_pdf(ctx, paper_id, "translated", renderer)
    assert after.blob_key != before.blob_key
    assert (
        "新的译文。" in PdfReader(io.BytesIO(ctx.blobs.get(after.blob_key))).pages[0].extract_text()
    )


@pytest.mark.parametrize(
    ("state_basis", "artifact_basis"), [("open", "subscribed"), ("subscribed", "open")]
)
def test_subscription_license_cannot_be_upgraded(translated_paper, state_basis, artifact_basis):
    harness, paper_id = translated_paper
    ctx = harness.ctx
    state = ctx.store.papers.get_fulltext(paper_id)
    original = ctx.store.papers.get_artifact(state.pdf_sha256, "pdf")
    source = ctx.blobs.get(original.blob_key) + b"\n"
    digest = hashlib.sha256(source).hexdigest()
    blob_key = f"pdf/custom/{digest}.pdf"
    ctx.blobs.put(blob_key, source)
    ctx.store.papers.add_artifact(
        replace(
            original,
            sha256=digest,
            blob_key=blob_key,
            size=len(source),
            license_basis=artifact_basis,
        ),
        ctx.now_iso(),
    )
    ctx.store.papers.save_fulltext(
        replace(state, pdf_sha256=digest, license_basis=state_basis), ctx.now_iso()
    )
    result = export_pdf(ctx, paper_id, "translated", VectorTranslatedPdfRenderer())
    digest = hashlib.sha256(ctx.blobs.get(result.blob_key)).hexdigest()
    assert ctx.store.papers.get_artifact(digest, "translated_pdf").license_basis == "subscribed"


def test_server_generation_download_and_security(translated_paper):
    harness, paper_id = translated_paper
    security = LocalSecurity(port=48123, launch_token="wave9-export")
    client = TestClient(create_app(harness.ctx, security, None), base_url="http://127.0.0.1:48123")
    url = f"/api/papers/{paper_id}/translated-pdf"
    assert client.get(url).status_code == 401
    client.get("/launch?token=wave9-export", follow_redirects=False)
    assert client.post(url, json={"mode": "translated"}).status_code == 403
    csrf = client.get("/api/session").json()["csrf_token"]
    response = client.post(url, json={"mode": "translated"}, headers={"X-CSRF-Token": csrf})
    assert response.status_code == 200
    assert response.json()["pages"] == 2
    downloaded = client.get(response.json()["download_url"])
    assert downloaded.headers["content-type"] == "application/pdf"
    assert downloaded.headers["cache-control"] == "no-store"
    assert (
        downloaded.headers["content-disposition"]
        == 'attachment; filename="litgleaner-translated.pdf"'
    )
    assert len(PdfReader(io.BytesIO(downloaded.content)).pages) == 2
    assert len(PdfReader(io.BytesIO(client.get(url).content)).pages) == 4
    assert client.get(url, params={"mode": "invalid"}).status_code == 422
    assert (
        client.post(url, json={"mode": "invalid"}, headers={"X-CSRF-Token": csrf}).status_code
        == 422
    )
    assert client.get("/api/papers/missing/translated-pdf").status_code == 404


def test_missing_source_and_missing_document_fail_cleanly(translated_paper):
    harness, paper_id = translated_paper
    ctx = harness.ctx
    renderer = VectorTranslatedPdfRenderer()
    with pytest.raises(NotFound):
        export_pdf(ctx, "missing", "translated", renderer)
    state = ctx.store.papers.get_fulltext(paper_id)
    ctx.store.papers.save_fulltext(replace(state, doc_key=None), ctx.now_iso())
    with pytest.raises(InvalidRequest):
        export_pdf(ctx, paper_id, "translated", renderer)


def test_export_uses_one_document_snapshot_during_reparse(translated_paper, monkeypatch):
    harness, paper_id = translated_paper
    ctx = harness.ctx
    state = ctx.store.papers.get_fulltext(paper_id)
    old_document = load_document(ctx, state.doc_key)
    new_document = replace(old_document, blocks=tuple(reversed(old_document.blocks)))
    new_key = state.doc_key + ".new"
    ctx.blobs.put(new_key, compress_json(new_document.to_dict()))
    reads = []

    def changing_state(self, requested):
        assert requested == paper_id
        reads.append(requested)
        return state if len(reads) == 1 else replace(state, doc_key=new_key)

    monkeypatch.setattr(type(ctx.store.papers), "get_fulltext", changing_state)
    result = export_pdf(ctx, paper_id, "translated", VectorTranslatedPdfRenderer())
    page = PdfReader(io.BytesIO(ctx.blobs.get(result.blob_key))).pages[0]
    assert "译文0。" in page.extract_text()
    assert "译文4。" not in page.extract_text()
    assert len(reads) == 1
