"""论文事实入库、去重补空及手工添加的同一条链路。"""

import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

import pytest
from alembic import command
from sqlalchemy import text
from tests.e2e.conftest import _write_config

from litgleaner.application import inbox
from litgleaner.application.codec import decompress
from litgleaner.application.stages.discover import DiscoverStage, resolve_record
from litgleaner.bootstrap import build_context
from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.identity import Alias
from litgleaner.domain.paper import Paper, SourceRecord
from litgleaner.domain.query import IdentifierLookup
from litgleaner.infra.config import load_config
from litgleaner.infra.db.migrate import alembic_config, upgrade_database
from litgleaner.infra.db.store import SqlStore
from litgleaner.ports.store import FullTextState


@pytest.fixture
def store(tmp_path):
    url = f"sqlite:///{tmp_path / 'facts.db'}"
    upgrade_database(url)
    result = SqlStore(url)
    yield result
    result.dispose()


def _paper(**facts):
    return Paper("P", "Original", "original", None, (), None, None, None, "t", **facts)


def _record(**facts):
    return SourceRecord(title="Original", doi="10.1000/original", **facts)


def test_paper_facts_roundtrip_on_get_and_title_lookup(store):
    expected = _paper(publication_types=("Review", "Meta-Analysis"), citation_count=0)
    store.papers.insert(expected)
    assert store.papers.get("P") == expected
    assert store.papers.find_by_title_key("original") == (expected,)


def test_alias_match_fills_only_missing_metadata_then_preserves_first_facts(store):
    paper_id = resolve_record(store.papers, _record(), "t")
    richer = _record(publication_types=("Review",), citation_count=0, abstract="Known abstract")
    assert resolve_record(store.papers, richer, "t2") == paper_id
    before = store.papers.get(paper_id)
    changed = _record(publication_types=("Article",), citation_count=100, abstract="Changed")
    assert resolve_record(store.papers, changed, "t3") == paper_id
    assert resolve_record(store.papers, _record(), "t4") == paper_id
    assert store.papers.get(paper_id) == before
    assert (before.publication_types, before.citation_count) == (("Review",), 0)
    assert before.abstract == "Known abstract"


def test_title_author_match_carries_facts_and_new_alias_without_new_paper(store):
    common = {"title": "A Long Original Paper Title", "authors": ("Ada Lovelace",)}
    old = SourceRecord(**common, arxiv_id="1907.10485")
    paper_id = resolve_record(store.papers, old, "t")
    richer = SourceRecord(**common, doi="10.1000/new", publication_types=("Article",))
    assert resolve_record(store.papers, richer, "t2") == paper_id
    assert store.papers.get(paper_id).publication_types == ("Article",)
    assert store.papers.find_ids_by_aliases((Alias("doi", "10.1000/new"),)) == {paper_id}


def test_fill_empty_array_once_without_erasing_known_count_or_emptying_types(store):
    store.papers.insert(_paper(citation_count=12))
    store._db.write(text("UPDATE paper SET publication_types='[ ]' WHERE id='P'"))
    store.papers.fill_missing("P", {"publication_types": "[]", "citation_count": 0})
    assert store.papers.get("P").publication_types == ()
    store.papers.fill_missing("P", {"publication_types": '["Review"]'})
    store.papers.fill_missing("P", {"publication_types": "[]", "citation_count": None})
    assert store.papers.get("P") == _paper(publication_types=("Review",), citation_count=12)


def test_concurrent_alias_resolution_reuses_one_paper_and_first_nonempty_types(store):
    paper_id = resolve_record(store.papers, _record(), "t")
    barrier = Barrier(2)

    def enrich(kind):
        barrier.wait(timeout=5)
        with store.atomic():
            return resolve_record(store.papers, _record(publication_types=(kind,)), "later")

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(enrich, ("Review", "Article"))) == [paper_id, paper_id]
    assert store.papers.get(paper_id).publication_types in (("Review",), ("Article",))
    assert len(store.papers.find_by_title_key("original")) == 1


def test_conflicting_aliases_do_not_write_facts_to_either_candidate(store):
    first = resolve_record(store.papers, _record(), "t")
    other = replace(_paper(), id="other", title="Another", title_key="another")
    store.papers.insert(other)
    store.papers.add_aliases("other", (Alias("arxiv", "1907.10485"),))
    conflict = _record(arxiv_id="1907.10485", publication_types=("Review",), citation_count=3)
    resolve_record(store.papers, conflict, "t2")
    assert store.papers.get(first).publication_types == store.papers.get("other").publication_types
    assert (
        store.papers.get(first).citation_count is store.papers.get("other").citation_count is None
    )
    (candidate,) = store.papers.list_merge_candidates()
    assert {candidate.source_paper_id, candidate.target_paper_id} == {first, "other"}
    assert candidate.reason == "alias_conflict"
    assert resolve_record(store.papers, conflict, "retry") == min(first, "other")
    assert store.papers.list_merge_candidates() == (candidate,)


@pytest.fixture
def ctx(tmp_path):
    _write_config(tmp_path)
    config = load_config(tmp_path / "config")
    upgrade_database(config.database_url)
    context = build_context(config)
    (tmp_path / "config/demo/papers.json").write_text(
        json.dumps(
            [
                {
                    "title": "Source original",
                    "doi": "10.1000/original",
                    "publication_types": ["Review"],
                    "citation_count": 42,
                }
            ]
        ),
        encoding="utf-8",
    )
    yield context
    context.store.dispose()


@pytest.mark.parametrize("method", ["identifier", "pdf"])
def test_inbox_preserves_source_facts_and_offline_duplicate_does_not_erase_them(ctx, method):
    if method == "identifier":
        item = inbox.add_identifier(ctx, "10.1000/original")
    else:
        item = inbox.add_pdf(ctx, "paper.pdf", b"%PDF-1.7\n", "10.1000/original")
    assert item.status == "done"
    before = ctx.store.papers.get(item.paper_id)
    assert (before.publication_types, before.citation_count) == (("Review",), 42)
    offline = replace(ctx, sources={})
    duplicate = inbox.add_identifier(offline, "10.1000/original")
    assert duplicate.paper_id == item.paper_id
    assert ctx.store.papers.get(item.paper_id) == before


def test_discover_preserves_source_facts_and_archives_original_response(ctx, tmp_path):
    query = IdentifierLookup(doi="10.1000/original")
    payload = {"source": "alpha", "query": query.model_dump()}
    DiscoverStage().process(ctx, payload)
    paper_id = next(iter(ctx.store.papers.find_ids_by_aliases((Alias("doi", query.doi),))))
    assert ctx.store.papers.get(paper_id).publication_types == ("Review",)
    assert ctx.store.papers.get(paper_id).citation_count == 42
    original = (tmp_path / "config/demo/papers.json").read_bytes()
    (old_key,) = ctx.store._db.fetch(
        text("SELECT raw_key FROM sighting WHERE paper_id=:id").bindparams(id=paper_id)
    )[0]
    (attempt,) = ctx.store.source_captures.list("alpha")
    (saved,) = ctx.store.source_captures.inputs(attempt.id)
    assert old_key.startswith("raw/alpha/") and saved.blob_key.startswith("source_inputs/")
    assert (
        decompress(ctx.blobs.get(old_key)) == decompress(ctx.blobs.get(saved.blob_key)) == original
    )


@pytest.mark.parametrize(
    "evidence, reason",
    [
        (({"authors": ["Ada Lovelace"]}, {"authors": ["A. Lovelace"]}), "fuzzy_title_author"),
        (({"published_at": "2024-01-01"}, {"published_at": "2024-12-01"}), "fuzzy_title_year"),
    ],
)
def test_discover_persists_one_fuzzy_candidate_without_auto_merging(
    ctx, tmp_path, evidence, reason
):
    records = (
        {
            "title": "Robust Fault Diagnosis for Industrial Control Systems",
            "doi": "10.1000/fault-a",
            **evidence[0],
        },
        {
            "title": "Robust Fault Diagnosis for Industrial Control System",
            "doi": "10.1000/fault-b",
            **evidence[1],
        },
    )
    for record in (*records, records[1]):
        (tmp_path / "config/demo/papers.json").write_text(json.dumps([record]), encoding="utf-8")
        query = IdentifierLookup(doi=record["doi"])
        DiscoverStage().process(ctx, {"source": "alpha", "query": query.model_dump()})

    papers = ctx.store.papers
    ids = papers.find_ids_by_aliases(tuple(Alias("doi", record["doi"]) for record in records))
    assert len(ids) == 2
    (candidate,) = papers.list_merge_candidates()
    assert {candidate.source_paper_id, candidate.target_paper_id} == ids
    assert candidate.reason == reason
    assert 0.9 <= candidate.score < 1
    assert candidate.status == "pending"


def _same_title_candidate(store):
    common = {"title": "A Long Original Paper Title"}
    first = SourceRecord(**common, authors=("Ada Lovelace",), arxiv_id="1907.10485")
    second = SourceRecord(**common, authors=("Grace Hopper",), doi="10.1000/other")
    resolve_record(store.papers, first, "first")
    resolve_record(store.papers, second, "second")
    (candidate,) = store.papers.list_merge_candidates()
    return candidate


@pytest.mark.parametrize("decision, opposite", [("accepted", "rejected"), ("rejected", "accepted")])
def test_merge_review_is_terminal_idempotent_and_audited(store, decision, opposite):
    candidate = _same_title_candidate(store)
    assert candidate.reason == "same_title"
    assert store.papers.decide_merge_candidate("missing", decision, "reviewed") is None

    result = store.papers.decide_merge_candidate(candidate.id, decision, "reviewed")
    assert result == replace(
        candidate, status=decision, decided_at="reviewed", detail=result.detail
    )
    assert (result.detail is not None) == (decision == "accepted")
    assert store.papers.decide_merge_candidate(candidate.id, decision, "retry") == result
    assert not store.papers.add_merge_candidate(candidate)
    with pytest.raises(InvalidRequest, match="已处理"):
        store.papers.decide_merge_candidate(candidate.id, opposite, "opposite")
    assert store.papers.list_merge_candidates() == ()
    assert store.papers.list_merge_candidates(status=decision) == (result,)
    assert store.papers.list_merge_candidates(status=None) == (result,)

    (row,) = store._db.fetch(
        text("SELECT status, detail FROM merge_log WHERE kind = 'candidate_decision'")
    )
    assert row.status == decision
    assert json.loads(row.detail) == {
        "candidate_id": candidate.id,
        "source_paper_id": candidate.source_paper_id,
        "target_paper_id": candidate.target_paper_id,
    }


def test_merge_review_rolls_back_if_audit_fails(store, monkeypatch):
    candidate = _same_title_candidate(store)
    source_aliases = store.papers.aliases_of(candidate.source_paper_id)

    def fail_audit(*args):
        raise RuntimeError("audit write failed")

    monkeypatch.setattr(store.papers, "log_merge", fail_audit)
    with pytest.raises(RuntimeError, match="audit write failed"):
        store.papers.decide_merge_candidate(candidate.id, "accepted", "reviewed")
    assert store.papers.list_merge_candidates() == (candidate,)
    assert store.papers.aliases_of(candidate.source_paper_id) == source_aliases


def test_merge_accept_consolidates_rows_and_undo_restores_source_and_target(store):
    candidate = _same_title_candidate(store)
    source = next(iter(store.papers.find_ids_by_aliases((Alias("doi", "10.1000/other"),))))
    target = next(iter(store.papers.find_ids_by_aliases((Alias("arxiv", "1907.10485"),))))
    aliases_before = store.papers.aliases_of(source), store.papers.aliases_of(target)
    papers_before = store.papers.get(source), store.papers.get(target)
    fulltexts_before = {
        source: FullTextState(source, "unavailable"),
        target: FullTextState(target, "failed"),
    }
    for state in fulltexts_before.values():
        store.papers.save_fulltext(state, "2026-01-01")
    store.papers.record_sighting(source, "feed", "shared", "source-first", "2026-01-01")
    store.papers.record_sighting(source, "feed", "shared", "source-last", "2026-01-04")
    store.papers.record_sighting(target, "feed", "shared", "target-first", "2026-01-02")
    store.papers.record_sighting(target, "feed", "shared", "target-last", "2026-01-03")
    store.papers.record_sighting(source, "feed", "source-only", "source-only", "2026-01-02")
    store.papers.record_sighting(target, "feed", "target-only", "target-only", "2026-01-02")
    sightings_before = _sightings(store)

    accepted = store.papers.decide_merge_candidate(candidate.id, "accepted", "accepted-at")
    assert (accepted.source_paper_id, accepted.target_paper_id) == (source, target)
    assert accepted.detail is not None
    assert store.papers.aliases_of(source) == ()
    assert set(store.papers.aliases_of(target)) == set(aliases_before[0] + aliases_before[1])
    assert _sightings(store) == {
        (target, "feed", "shared"): ("source-last", "2026-01-01", "2026-01-04"),
        (target, "feed", "source-only"): ("source-only", "2026-01-02", "2026-01-02"),
        (target, "feed", "target-only"): ("target-only", "2026-01-02", "2026-01-02"),
    }
    assert (store.papers.get(source), store.papers.get(target)) == papers_before
    assert store.papers.fulltexts_of((source, target)) == fulltexts_before

    undone = store.papers.undo_merge_candidate(candidate.id, "undone-at")
    assert undone.status == "undone"
    assert store.papers.undo_merge_candidate(candidate.id, "retried") == undone
    assert (store.papers.aliases_of(source), store.papers.aliases_of(target)) == aliases_before
    assert _sightings(store) == sightings_before
    assert (store.papers.get(source), store.papers.get(target)) == papers_before
    assert store.papers.fulltexts_of((source, target)) == fulltexts_before
    assert store.papers.list_merge_candidates(status="undone") == (undone,)
    assert [
        row.status
        for row in store._db.fetch(
            text("SELECT status FROM merge_log WHERE kind = 'candidate_decision' ORDER BY id")
        )
    ] == ["accepted", "undone"]


@pytest.mark.parametrize("drift", ["alias", "sighting"])
def test_merge_undo_refuses_drift_without_changing_facts(store, drift):
    candidate = _same_title_candidate(store)
    source = candidate.source_paper_id
    target = candidate.target_paper_id
    store.papers.record_sighting(source, "feed", "shared", "original", "2026-01-01")
    accepted = store.papers.decide_merge_candidate(candidate.id, "accepted", "accepted-at")
    if drift == "alias":
        store.papers.add_aliases(source, (Alias("doi", "10.1000/new-since-merge"),))
    else:
        store.papers.record_sighting(target, "feed", "shared", "updated", "2026-01-02")
    aliases_before = store.papers.aliases_of(source), store.papers.aliases_of(target)
    sightings_before = _sightings(store)

    with pytest.raises(InvalidRequest, match="合并后已变化"):
        store.papers.undo_merge_candidate(candidate.id, "undone-at")
    assert store.papers.list_merge_candidates(status="accepted") == (accepted,)
    assert (store.papers.aliases_of(source), store.papers.aliases_of(target)) == aliases_before
    assert _sightings(store) == sightings_before


def test_overlapping_accepted_merges_can_be_undone_in_reverse_order(store):
    first = _same_title_candidate(store)
    third = replace(_paper(), id="third", title="Third paper", title_key="thirdpaper")
    store.papers.insert(third)
    second = replace(first, id="second-candidate", source_paper_id=third.id)
    assert store.papers.add_merge_candidate(second)
    store.papers.decide_merge_candidate(first.id, "accepted", "first-accept")
    store.papers.decide_merge_candidate(second.id, "accepted", "second-accept")

    with pytest.raises(InvalidRequest, match="后续合并"):
        store.papers.undo_merge_candidate(first.id, "too-early")
    assert store.papers.undo_merge_candidate(second.id, "second-undo").status == "undone"
    assert store.papers.undo_merge_candidate(first.id, "first-undo").status == "undone"


@pytest.mark.parametrize("competing_endpoint", ["source", "target", "cycle"])
def test_merge_accept_refuses_previously_merged_endpoints_without_writes(store, competing_endpoint):
    record = SourceRecord(
        title="Robust Fault Diagnosis for Industrial Control Systems", authors=("Ada Lovelace",)
    )
    resolve_record(store.papers, record, "first", match_title=False)
    resolve_record(
        store.papers,
        record.model_copy(update={"title": record.title[:-1]}),
        "second",
        match_title=False,
    )
    source = resolve_record(
        store.papers, record.model_copy(update={"title": record.title + " Study"}), "source"
    )
    first, second = store.papers.list_merge_candidates()
    assert first.source_paper_id == second.source_paper_id == source
    store.papers.record_sighting(source, "feed", "query", "raw", "now")
    accepted = store.papers.decide_merge_candidate(first.id, "accepted", "accepted-at")
    if competing_endpoint != "source":
        second = replace(
            second,
            id="reverse-candidate",
            source_paper_id=(
                first.target_paper_id if competing_endpoint == "cycle" else second.target_paper_id
            ),
            target_paper_id=source,
        )
        assert store.papers.add_merge_candidate(second)
    tables = ("paper_alias", "sighting", "merge_candidate", "merge_log")
    before = {name: store._db.fetch(text(f"SELECT * FROM {name}")) for name in tables}

    with pytest.raises(InvalidRequest, match="先撤销"):
        store.papers.decide_merge_candidate(second.id, "accepted", "second-accept")
    assert {name: store._db.fetch(text(f"SELECT * FROM {name}")) for name in tables} == before
    assert store.papers.list_merge_candidates(status="accepted") == (accepted,)
    (neighbor,) = store.papers.find_merge_neighbors(store.papers.get(source).title_key, fuzzy=False)
    assert neighbor.id == first.target_paper_id


def test_merge_undo_preserves_unrelated_later_sightings(store):
    candidate = _same_title_candidate(store)
    source = candidate.source_paper_id
    target = candidate.target_paper_id
    store.papers.record_sighting(source, "feed", "original", "original", "2026-01-01")
    before = _sightings(store)
    store.papers.decide_merge_candidate(candidate.id, "accepted", "accepted-at")
    for paper_id in (source, target):
        store.papers.record_sighting(paper_id, "feed", "new-query", "new", "2026-01-02")
    assert store.papers.undo_merge_candidate(candidate.id, "undone-at").status == "undone"
    assert _sightings(store) == {
        **before,
        (source, "feed", "new-query"): ("new", "2026-01-02", "2026-01-02"),
        (target, "feed", "new-query"): ("new", "2026-01-02", "2026-01-02"),
    }


def test_merge_undo_rolls_back_restoration_if_audit_fails(store, monkeypatch):
    candidate = _same_title_candidate(store)
    store.papers.record_sighting(candidate.source_paper_id, "feed", "query", "raw", "first")
    accepted = store.papers.decide_merge_candidate(candidate.id, "accepted", "accepted-at")
    sightings_before = _sightings(store)
    aliases_before = store.papers.aliases_of(candidate.target_paper_id)

    def fail_audit(*args):
        raise RuntimeError("audit write failed")

    monkeypatch.setattr(store.papers, "log_merge", fail_audit)
    with pytest.raises(RuntimeError, match="audit write failed"):
        store.papers.undo_merge_candidate(candidate.id, "undone-at")
    assert store.papers.list_merge_candidates(status="accepted") == (accepted,)
    assert store.papers.aliases_of(candidate.source_paper_id) == ()
    assert store.papers.aliases_of(candidate.target_paper_id) == aliases_before
    assert _sightings(store) == sightings_before


def test_merge_undo_rejects_pending_or_rejected_candidates(store):
    candidate = _same_title_candidate(store)
    assert store.papers.undo_merge_candidate("missing", "now") is None
    with pytest.raises(InvalidRequest, match="只能撤销"):
        store.papers.undo_merge_candidate(candidate.id, "now")
    store.papers.decide_merge_candidate(candidate.id, "rejected", "now")
    with pytest.raises(InvalidRequest, match="只能撤销"):
        store.papers.undo_merge_candidate(candidate.id, "now")


def test_rediscovery_using_old_source_title_resolves_canonical_target_and_blocks_undo(store):
    first = SourceRecord(
        title="Robust Fault Diagnosis for Industrial Control Systems", authors=("Ada Lovelace",)
    )
    second = SourceRecord(title=first.title.removesuffix("s"), authors=first.authors)
    target = resolve_record(store.papers, first, "first")
    source = resolve_record(store.papers, second, "second")
    (candidate,) = store.papers.list_merge_candidates()
    store.papers.decide_merge_candidate(candidate.id, "accepted", "accepted-at")

    rediscovered = second.model_copy(update={"doi": "10.1000/rediscovered"})
    assert resolve_record(store.papers, rediscovered, "rediscovered-at") == target
    assert store.papers.aliases_of(source) == ()
    assert store.papers.find_ids_by_aliases((Alias("doi", "10.1000/rediscovered"),)) == {target}
    with pytest.raises(InvalidRequest, match="合并后已变化"):
        store.papers.undo_merge_candidate(candidate.id, "undone-at")


def test_merge_neighbors_follow_chains_deduplicate_and_keep_source_title_evidence(store):
    first = _same_title_candidate(store)
    store.papers.decide_merge_candidate(first.id, "accepted", "first-accept")
    final = replace(_paper(), id="final-target", title="Another distinct title")
    store.papers.insert(final)
    second = replace(
        first, id="second", source_paper_id=first.target_paper_id, target_paper_id=final.id
    )
    assert store.papers.add_merge_candidate(second)
    store.papers.decide_merge_candidate(second.id, "accepted", "second-accept")

    key = store.papers.get(first.source_paper_id).title_key
    (neighbor,) = store.papers.find_merge_neighbors(key, fuzzy=False)
    assert neighbor.id == final.id and neighbor.title_key == key
    rediscovered = SourceRecord(title="A Long Original Paper Title", authors=("Ada Lovelace",))
    assert resolve_record(store.papers, rediscovered, "rediscovered") == final.id

    store._db.write(
        text("UPDATE merge_candidate SET target_paper_id=:source WHERE id='second'").bindparams(
            source=first.source_paper_id
        )
    )
    with pytest.raises(InvalidRequest, match="循环"):
        store.papers.find_merge_neighbors(key, fuzzy=False)


def _sightings(store):
    return {
        (row.paper_id, row.source, row.query_hash): (
            row.raw_key,
            row.first_seen_at,
            row.last_seen_at,
        )
        for row in store._db.fetch(text("SELECT * FROM sighting"))
    }


def test_title_matching_opt_out_skips_candidates(store):
    first = SourceRecord(title="Robust Control for Industrial Systems", authors=("Ada Lovelace",))
    second = SourceRecord(title=first.title.removesuffix("s"), authors=first.authors)
    original = resolve_record(store.papers, first, "first")
    separate = resolve_record(store.papers, second, "second", match_title=False)
    assert original != separate
    assert store.papers.list_merge_candidates() == ()


def test_merge_migration_matches_a_legacy_paper_and_guards_downgrade(tmp_path):
    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    config = alembic_config(url)
    command.upgrade(config, "0037")
    store = SqlStore(url)
    try:
        legacy = SourceRecord(
            title="Robust Fault Diagnosis for Industrial Control Systems",
            authors=("Ada Lovelace",),
            arxiv_id="1907.10485",
        )
        original = resolve_record(store.papers, legacy, "first", match_title=False)
        command.upgrade(config, "0038")
        assert store.papers.list_merge_candidates() == ()
        columns = {
            row.name: row.type
            for row in store._db.fetch(text("PRAGMA table_info(merge_candidate)"))
        }
        assert columns == {
            "id": "TEXT",
            "source_paper_id": "TEXT",
            "target_paper_id": "TEXT",
            "reason": "TEXT",
            "score": "REAL",
            "status": "TEXT",
            "created_at": "TEXT",
            "decided_at": "TEXT",
            "detail": "TEXT",
        }
        command.downgrade(config, "0037")
        (row,) = store._db.fetch(
            text("SELECT title FROM paper WHERE id = :id").bindparams(id=original)
        )
        assert row.title == legacy.title
        upgrade_database(url)
        assert store.papers.list_merge_candidates() == ()
        related = SourceRecord(
            title=legacy.title.removesuffix("s"), authors=legacy.authors, doi="10.1000/related"
        )
        new = resolve_record(store.papers, related, "second")
        (candidate,) = store.papers.list_merge_candidates()
        assert (candidate.source_paper_id, candidate.target_paper_id) == (new, original)
        with pytest.raises(RuntimeError, match="降级会丢失"):
            command.downgrade(config, "0037")
        assert store.papers.list_merge_candidates() == (candidate,)
    finally:
        store.dispose()
