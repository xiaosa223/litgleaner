import sqlite3
from contextlib import closing
from datetime import date

import httpx
import pytest
import zstandard

from litgleaner import bootstrap
from litgleaner.adapters.fakes.source import FakeSource
from litgleaner.adapters.secrets import SystemSecretStore
from litgleaner.adapters.sources.pubmed import PubMedSource
from litgleaner.application.stages.discover import DiscoverStage
from litgleaner.domain.errors import SchemaChanged
from litgleaner.domain.query import InboxDrain, JournalWatch, KeywordSearch
from litgleaner.source_replay import SOURCE_DECODER_VERSION, replay_sources
from tests.e2e.conftest import paper
from tests.helpers.http import FIXTURES, fixture_bytes, fixture_json


def _discover(ctx, query, name="alpha"):
    DiscoverStage().process(ctx, {"source": name, "query": query.model_dump(mode="json")})


def _block_adoption(ctx, monkeypatch, query, name="alpha"):
    def fail(*args):
        raise RuntimeError("adoption interrupted")

    with monkeypatch.context() as patch:
        patch.setattr(ctx.store.papers, "record_sighting", fail)
        with pytest.raises(RuntimeError, match="adoption interrupted"):
            _discover(ctx, query, name)


def _block_external_io(monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("replay attempted external I/O")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", forbidden)
    monkeypatch.setattr(SystemSecretStore, "get", forbidden)
    monkeypatch.setattr("litgleaner.adapters.zotero.source.discover_data_dir", forbidden)
    monkeypatch.setattr("litgleaner.adapters.common.http._pause", forbidden)


def test_discovery_replay_recovers_rolled_back_facts_with_original_cursor(harness, monkeypatch):
    harness.write_papers([paper("Already passed"), paper("Recovered")])
    ctx = harness.ctx
    store = ctx.store
    query = JournalWatch(issns=("B", "A"))
    store.papers.set_cursor("alpha", query.hash, "1", ctx.now_iso())

    _block_adoption(ctx, monkeypatch, query)
    (harness.root / "config/demo/papers.json").unlink()
    store.papers.set_cursor("alpha", query.hash, "", ctx.now_iso())
    _block_external_io(monkeypatch)

    before = store.stats()
    (attempt,) = store.source_captures.list("alpha")
    report = replay_sources(store, ctx.blobs, "alpha")
    assert report.dry_run and report.outcomes[0].status == "validated"
    assert store.stats() == before
    assert not store.source_captures.replay_completed(attempt.id, SOURCE_DECODER_VERSION)
    report = replay_sources(store, ctx.blobs, "alpha", dry_run=False)
    assert [entry.status for entry in report.outcomes] == ["replayed"]
    assert store.stats()["paper"] == 1
    assert store.stats()["sighting"] == 0
    assert store.papers.get_cursor("alpha", query.hash) == ""
    assert replay_sources(store, ctx.blobs, "alpha", dry_run=False).outcomes[0].status == "skipped"
    report = replay_sources(store, ctx.blobs, "alpha", dry_run=False, decoder_version="test-v2")
    assert report.outcomes[0].status == "replayed"
    assert store.stats()["paper"] == 1
    assert len(store.source_captures.list("alpha")) == 1
    assert harness.llm_calls() == 0


def test_corrupt_completed_capture_blocks_all_writes_until_excluded(harness, monkeypatch):
    ctx = harness.ctx
    store = ctx.store
    query = JournalWatch(issns=("A",))
    harness.write_papers([paper("Original")])
    _block_adoption(ctx, monkeypatch, query)
    replay_sources(store, ctx.blobs, "alpha", dry_run=False)
    (completed,) = store.source_captures.list("alpha")
    (item,) = store.source_captures.inputs(completed.id)
    payload = zstandard.ZstdDecompressor().decompress(ctx.blobs.get(item.blob_key))
    ctx.blobs.put(item.blob_key, zstandard.ZstdCompressor().compress(payload.replace(b"O", b"X")))
    harness.clock.advance(days=1)
    harness.write_papers([paper("Pending")])
    _block_adoption(ctx, monkeypatch, query)
    before = store.stats()
    _block_external_io(monkeypatch)

    result = replay_sources(store, ctx.blobs, "alpha", dry_run=False)
    outcomes = {entry.attempt_id: entry for entry in result.outcomes}
    assert outcomes[completed.id].status == "failed"
    assert "摘要" in outcomes[completed.id].reason
    assert sorted(entry.status for entry in result.outcomes) == ["failed", "skipped"]
    assert store.stats() == before

    result = replay_sources(store, ctx.blobs, "alpha", since="2026-11-04", dry_run=False)
    assert [entry.status for entry in result.outcomes] == ["replayed"]
    assert store.stats()["paper"] == 2


def test_receipt_failure_rolls_back_resolution_and_all_receipts(harness, monkeypatch):
    ctx = harness.ctx
    store = ctx.store
    query = JournalWatch(issns=("A",))
    for title in ("First", "Second"):
        harness.write_papers([paper(title)])
        _block_adoption(ctx, monkeypatch, query)
    original = store.source_captures.complete_replay
    first, second = store.source_captures.list("alpha")

    def fail(attempt_id, version, now):
        if attempt_id == second.id:
            raise OSError("receipt insert interrupted")
        original(attempt_id, version, now)

    with monkeypatch.context() as patch:
        patch.setattr(store.source_captures, "complete_replay", fail)
        with pytest.raises(OSError, match="receipt insert interrupted"):
            replay_sources(store, ctx.blobs, "alpha", dry_run=False)
    assert store.stats()["paper"] == 0
    assert not store.source_captures.replay_completed(first.id, SOURCE_DECODER_VERSION)
    assert not store.source_captures.replay_completed(second.id, SOURCE_DECODER_VERSION)
    result = replay_sources(store, ctx.blobs, "alpha", dry_run=False)
    assert [entry.status for entry in result.outcomes] == ["replayed", "replayed"]


def test_http_replay_uses_frozen_date_public_request_and_credential_presence(harness, monkeypatch):
    frozen_day = date(2024, 2, 3)
    monkeypatch.setenv(bootstrap.NCBI_KEY, "capture-fixture-token")
    monkeypatch.setenv(bootstrap.CONTACT_EMAIL, "recorded@example.invalid")
    calls = []

    def handler(request):
        calls.append(request)
        assert request.url.params["api_key"] == "capture-fixture-token"
        assert request.url.params["email"] == "recorded@example.invalid"
        if request.url.path.endswith("esearch.fcgi"):
            return httpx.Response(
                302,
                headers={
                    "Location": str(request.url).replace(
                        "esearch.fcgi",
                        "search-redirect",
                    )
                },
            )
        if request.url.path.endswith("search-redirect"):
            return httpx.Response(200, json=fixture_json("pubmed", "esearch.json"))
        return httpx.Response(200, content=fixture_bytes("pubmed", "efetch.xml"))

    def build(args):
        return PubMedSource(
            args.name,
            args.options,
            contact_email=args.contact,
            api_key=args.optional_secret(bootstrap.NCBI_KEY),
            today=lambda: frozen_day,
            transport=httpx.MockTransport(handler),
        )

    harness.edit_yaml(
        "sources.yaml",
        lambda config: config.update(
            sources={
                "pubmed": {
                    "adapter": "pubmed",
                    "optional_env": [bootstrap.NCBI_KEY],
                    "options": {"base_url": "https://recorded.invalid", "min_interval_seconds": 0},
                }
            }
        ),
    )
    with monkeypatch.context() as patch:
        patch.setitem(bootstrap.SOURCES, "pubmed", build)
        ctx = harness.rebuild()
        query = KeywordSearch(terms=("fault detection",))
        _block_adoption(ctx, monkeypatch, query, "pubmed")
    assert len(calls) == 3

    _block_external_io(monkeypatch)
    monkeypatch.delenv(bootstrap.NCBI_KEY)
    monkeypatch.setenv(bootstrap.CONTACT_EMAIL, "different@example.invalid")
    report = replay_sources(ctx.store, ctx.blobs, "pubmed", dry_run=False)
    assert [(entry.status, entry.reason) for entry in report.outcomes] == [("replayed", None)]
    assert ctx.store.stats()["paper"] > 0
    assert ctx.store.papers.get_cursor("pubmed", query.hash) is None


def test_local_zotero_replay_keeps_original_sql_page_boundary(harness, monkeypatch):
    directory = harness.root / "local-zotero"
    directory.mkdir()
    local_db = directory / "zotero.sqlite"
    with closing(sqlite3.connect(local_db)) as db, db:
        db.executescript((FIXTURES / "zotero/schema.sql").read_text())
        for item_id, timestamp in ((1, "08:00:00"), (2, "09:00:00"), (3, "09:00:00")):
            db.execute(
                "INSERT INTO items(itemID,itemTypeID,dateAdded,libraryID,key) VALUES(?,22,?,1,?)",
                (item_id, f"2026-11-01 {timestamp}", f"ITEM000{item_id}"),
            )
            db.execute(
                "INSERT INTO itemDataValues(valueID,value) VALUES(?,?)",
                (item_id, f"Zotero item {item_id}"),
            )
            db.execute("INSERT INTO itemData VALUES(?,1,?)", (item_id, item_id))
    harness.edit_yaml(
        "sources.yaml",
        lambda config: config.update(
            sources={
                "zotero": {
                    "adapter": "zotero",
                    "optional_env": [bootstrap.ZOTERO_KEY],
                    "options": {
                        "data_dir": str(directory),
                        "max_records": 2,
                        "lookback_days": None,
                    },
                },
            }
        ),
    )
    ctx = harness.rebuild()
    query = InboxDrain()
    _block_adoption(ctx, monkeypatch, query, "zotero")
    local_db.unlink()
    _block_external_io(monkeypatch)

    report = replay_sources(ctx.store, ctx.blobs, "zotero", dry_run=False)
    assert [(entry.status, entry.reason) for entry in report.outcomes] == [("replayed", None)]
    assert ctx.store.stats()["paper"] == 1
    assert ctx.store.papers.get_cursor("zotero", query.hash) is None


def test_replay_recovers_inputs_saved_before_parser_failure(harness, monkeypatch):
    harness.write_papers([paper("Recovered parser")])
    ctx = harness.ctx
    original = FakeSource.fetch

    def broken(self, query, cursor):
        original(self, query, cursor)
        raise SchemaChanged("parser later repaired")

    with monkeypatch.context() as patch:
        patch.setattr(FakeSource, "fetch", broken)
        with pytest.raises(SchemaChanged, match="parser later repaired"):
            _discover(ctx, JournalWatch(issns=("A",)))
    (attempt,) = ctx.store.source_captures.list("alpha")
    assert attempt.status == "raised"
    report = replay_sources(ctx.store, ctx.blobs, "alpha", dry_run=False)
    assert report.outcomes[0].status == "replayed"
    assert ctx.store.stats()["paper"] == 1


def test_replay_missing_blob_fails_without_writing_completion(harness, monkeypatch):
    harness.write_papers([paper("Missing input")])
    ctx = harness.ctx
    _block_adoption(ctx, monkeypatch, JournalWatch(issns=("A",)))
    (attempt,) = ctx.store.source_captures.list("alpha")
    (item,) = ctx.store.source_captures.inputs(attempt.id)
    ctx.blobs.delete(item.blob_key)
    for dry_run in (True, False):
        report = replay_sources(ctx.store, ctx.blobs, "alpha", dry_run=dry_run)
        assert report.outcomes[0].status == "failed"
    assert ctx.store.stats()["paper"] == 0
    assert not ctx.store.source_captures.replay_completed(attempt.id, SOURCE_DECODER_VERSION)


def test_replay_decode_errors_do_not_expose_exception_text(harness):
    path = harness.root / "config/demo/papers.json"
    path.write_bytes(b'{"private error message":')
    ctx = harness.ctx
    with pytest.raises(ValueError):
        _discover(ctx, JournalWatch(issns=("A",)))
    report = replay_sources(ctx.store, ctx.blobs, "alpha", dry_run=False)
    assert report.outcomes[0].status == "failed"
    assert report.outcomes[0].reason == "JSONDecodeError"
    assert "private error message" not in repr(report)
    assert ctx.store.stats()["paper"] == 0
