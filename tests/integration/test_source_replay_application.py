from dataclasses import replace

import pytest
from tests.integration.test_source_capture_repo import attempt, store

from litgleaner.application.replay import SOURCE_DECODER_VERSION, replay_sources
from litgleaner.domain.paper import SourceRecord
from litgleaner.ports.source_capture import ReplayMismatch

__all__ = ["store"]


def test_replay_preflights_every_page_before_writes_and_rechecks_completed_records(store):
    repo = store.source_captures
    for index in range(101):
        repo.start(attempt(f"capture-{index:03d}"))
    decoded = []

    def decode(capture, inputs):
        assert not inputs
        assert store.stats()["paper"] == 0
        assert not repo.replay_completed("capture-000", SOURCE_DECODER_VERSION)
        decoded.append(capture.id)
        return (SourceRecord(title=capture.id, doi=f"10.1000/{capture.id}"),)

    result = replay_sources(store, decode, "alpha", dry_run=False)
    assert len(decoded) == len(result.outcomes) == 101
    assert decoded == sorted(decoded)
    assert all(entry.status == "replayed" for entry in result.outcomes)
    assert store.stats()["paper"] == 101

    decoded.clear()

    def completed(capture, inputs):
        decoded.append(capture.id)
        return ()

    result = replay_sources(store, completed, "alpha", dry_run=False)
    assert len(decoded) == 101
    assert all(entry.status == "skipped" for entry in result.outcomes)


def test_replay_rechecks_capture_metadata_before_any_adoption(store):
    original = attempt()
    store.source_captures.start(original)

    def decode(capture, inputs):
        store.source_captures.finish(
            capture.id, "raised", capture.started_at, error_type="InterruptedError"
        )
        return (SourceRecord(title="Must not be adopted"),)

    with pytest.raises(ReplayMismatch, match="变更"):
        replay_sources(store, decode, "alpha", dry_run=False)
    assert store.stats()["paper"] == 0


def test_failed_preflight_does_not_stop_verification_of_later_captures(store):
    repo = store.source_captures
    first = attempt("first")
    second = replace(first, id="second")
    repo.start(first)
    repo.start(second)
    decoded = []

    def decode(capture, inputs):
        decoded.append(capture.id)
        if capture.id == "first":
            raise ValueError("private exception text")
        return (SourceRecord(title="Later record"),)

    report = replay_sources(store, decode, "alpha", dry_run=False)
    assert decoded == ["first", "second"]
    assert [entry.status for entry in report.outcomes] == ["failed", "skipped"]
    assert report.outcomes[0].reason == "ValueError"
    assert store.stats()["paper"] == 0
