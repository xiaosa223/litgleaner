import pytest
from typer.testing import CliRunner

from litgleaner.application.stages.discover import DiscoverStage
from litgleaner.cli import app
from litgleaner.domain.identity import Alias
from litgleaner.domain.query import JournalWatch
from litgleaner.source_replay import SOURCE_DECODER_VERSION
from tests.e2e.conftest import Harness, paper


def _capture_interrupted_discoveries(harness: Harness, monkeypatch):
    ctx = harness.ctx
    store = ctx.store
    query = JournalWatch(issns=("B", "A"))
    original_cursor = "1"
    store.papers.set_cursor("alpha", query.hash, original_cursor, ctx.now_iso())

    def fail_adoption(*_args):
        raise RuntimeError("adoption interrupted")

    for title in ("Older capture", "Recent capture"):
        harness.write_papers([paper("Before cursor"), paper(title)])
        with monkeypatch.context() as patch:
            patch.setattr(store.papers, "record_sighting", fail_adoption)
            with pytest.raises(RuntimeError, match="adoption interrupted"):
                DiscoverStage().process(
                    ctx, {"source": "alpha", "query": query.model_dump(mode="json")}
                )
        harness.clock.advance(days=1)

    older, recent = sorted(store.source_captures.list("alpha"), key=lambda item: item.started_at)
    since = recent.started_at[:10]
    assert older.started_at[:10] < since
    assert older.cursor == recent.cursor == original_cursor
    (harness.root / "config/demo/papers.json").unlink()
    return query, original_cursor, older, recent, since


def test_replay_cli_default_execute_missing_blob_since_and_cursor(harness: Harness, monkeypatch):
    query, original_cursor, older, recent, since = _capture_interrupted_discoveries(
        harness, monkeypatch
    )
    ctx = harness.ctx
    store = ctx.store
    before = store.stats()
    runner = CliRunner()

    def invoke(*options):
        result = runner.invoke(
            app,
            ["replay", "alpha", *options, "--config", str(harness.root / "config")],
        )
        assert store.papers.get_cursor("alpha", query.hash) == original_cursor
        return result

    default = invoke()
    assert default.exit_code == 0, default.output
    assert "mode\tdry-run" in default.stdout
    assert "attempt_count\t2" in default.stdout
    assert f"{older.id}\tvalidated" in default.stdout
    assert f"{recent.id}\tvalidated" in default.stdout
    assert default.stderr == ""
    assert store.stats() == before
    assert not store.source_captures.replay_completed(older.id, SOURCE_DECODER_VERSION)
    assert not store.source_captures.replay_completed(recent.id, SOURCE_DECODER_VERSION)

    filtered = invoke("--since", since)
    assert filtered.exit_code == 0, filtered.output
    assert "attempt_count\t1" in filtered.stdout
    assert f"{recent.id}\tvalidated" in filtered.stdout
    assert older.id not in filtered.output
    assert store.stats() == before

    (missing,) = store.source_captures.inputs(older.id)
    ctx.blobs.delete(missing.blob_key)
    for options in ((), ("--execute",)):
        failed = invoke(*options)
        assert failed.exit_code == 1, failed.output
        assert f"{older.id}\tfailed\t" in failed.stderr
        assert f"{older.id}\tfailed\t" not in failed.stdout
        assert store.stats() == before
        assert not store.source_captures.replay_completed(recent.id, SOURCE_DECODER_VERSION)

    executed = invoke("--execute", "--since", since)
    assert executed.exit_code == 0, executed.output
    assert "mode\texecute" in executed.stdout
    assert "attempt_count\t1" in executed.stdout
    assert f"{recent.id}\treplayed" in executed.stdout
    assert older.id not in executed.output
    assert executed.stderr == ""
    assert store.stats()["paper"] == 1
    assert store.stats()["sighting"] == 0
    assert store.papers.find_ids_by_aliases((Alias("doi", "10.1000/recent-capture"),))
    assert not store.papers.find_ids_by_aliases((Alias("doi", "10.1000/before-cursor"),))
    assert store.source_captures.replay_completed(recent.id, SOURCE_DECODER_VERSION)
    assert not store.source_captures.replay_completed(older.id, SOURCE_DECODER_VERSION)
    assert harness.llm_calls() == 0
