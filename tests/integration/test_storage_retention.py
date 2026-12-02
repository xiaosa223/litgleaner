import hashlib
import os
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.exc import OperationalError

from litgleaner.adapters.blobstore.local import LocalBlobStore
from litgleaner.application.documents import document_key, pdf_key
from litgleaner.domain.errors import ConfigError
from litgleaner.infra.config import load_config, load_read_settings
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.migrate import upgrade_database
from litgleaner.infra.db.retention_repo import SqlRetentionRepo
from litgleaner.infra.db.search_index import register_search_functions
from litgleaner.infra.db.store import SqlStore
from litgleaner.infra.run_lock import try_interactive_lock, try_run_lock
from litgleaner.infra.storage_admin import GCBusy
from litgleaner.infra.storage_admin import run_gc as collect_storage
from litgleaner.infra.storage_admin import storage_stats as count_storage

NOW = datetime(2026, 11, 28, tzinfo=UTC)
OLD = (NOW - timedelta(days=300)).isoformat()
PDF = hashlib.sha256(b"pdf").hexdigest()
DOC_KEY = document_key(PDF, "parser")
RAW_KEY = DOC_KEY.replace("doc/", "parser_raw/", 1).replace(".json.zst", ".zst")


def run_gc(config, **options):
    return collect_storage(config, LocalBlobStore(config.path(config.app.blob_root)), **options)


def storage_stats(config):
    return count_storage(config, LocalBlobStore(config.path(config.app.blob_root)))


@pytest.fixture
def config_dir(tmp_path):
    config = tmp_path / "config"
    config.mkdir()
    (config / "app.yaml").write_text(
        "database: db/store.db\nblob_root: blobs\narchive_dir: archive\n"
        "prompts_dir: prompts\ntimezone: UTC\n",
        encoding="utf-8",
    )
    (config / "channels.yaml").write_text("channels: {}\n", encoding="utf-8")
    (config / "sources.yaml").write_text("sources: {}\n", encoding="utf-8")
    (config / "llm.yaml").write_text("{}\n", encoding="utf-8")
    return config


@pytest.fixture
def settings(config_dir):
    config = load_config(config_dir)
    upgrade_database(config.database_url)
    return config


def write(config, statement, params=()):
    with closing(sqlite3.connect(config.database_path)) as connection, connection:
        register_search_functions(connection)
        connection.execute(statement, params)


def read(config, statement):
    with closing(sqlite3.connect(config.database_path)) as connection:
        return connection.execute(statement).fetchall()


def add_paper(config, paper_id="paper", *, tier="drop", license_basis="open", at=OLD, doc=DOC_KEY):
    write(
        config,
        "INSERT INTO paper(id,title,title_key,authors,first_seen_at) VALUES (?,?,?,'[]',?)",
        (paper_id, paper_id, paper_id, at),
    )
    write(
        config,
        "INSERT INTO fulltext(paper_id,status,pdf_sha256,doc_key,license_basis,updated_at) "
        "VALUES (?,'parsed',?,?,?,?)",
        (paper_id, PDF, doc, license_basis, at),
    )
    if tier is not None:
        write(
            config,
            "INSERT INTO assessment(paper_id,topic_id,topic_hash,semantic_hash,input_hash,levels,"
            "evidence,fulltext_used,model,prompt_version,created_at) "
            "VALUES (?,'topic','topic-hash','semantic','input','{}','[]',1,'fake','v1',?)",
            (paper_id, at),
        )
        write(
            config,
            "INSERT INTO score(assessment_id,policy_hash,score,tier,provisional,created_at) "
            "SELECT id,'policy',60,?,0,? FROM assessment WHERE paper_id=?",
            (tier, at, paper_id),
        )


def add_blob(config, key, kind, *, at=OLD, digest=PDF, pinned=False):
    path = config.path(config.app.blob_root) / key
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"stored")
    write(
        config,
        "INSERT INTO artifact(sha256,kind,blob_key,size,producer,pinned,created_at) "
        "VALUES (?,?,?,999,'fake',?,?)",
        (digest, kind, key, pinned, at),
    )
    return path


def add_job(config, payload, *, stage="parse", status="pending"):
    write(
        config,
        "INSERT INTO job(key,stage,payload,status,attempts,next_run_at,created_at,updated_at) "
        "VALUES ('job',?,?,?,0,?,?,?)",
        (stage, payload, status, OLD, OLD, OLD),
    )


def keys(items):
    return {item.key for item in items}


def test_default_preview_and_stats_do_not_create_or_change_storage(settings):
    add_paper(settings)
    pdf = add_blob(settings, pdf_key(PDF), "pdf")
    add_blob(settings, DOC_KEY, "doc")
    archive = settings.path(settings.app.archive_dir)
    archive.mkdir()
    (archive / "record.json").write_bytes(b"{}")
    before = {
        path: (path.stat().st_mtime_ns, path.read_bytes())
        for path in settings.root.rglob("*")
        if path.is_file()
    }

    report = run_gc(settings, now=NOW)
    counts = storage_stats(settings)

    assert report.dry_run and not report.deleted and not report.failures
    assert keys(report.candidates) == {pdf_key(PDF), DOC_KEY}
    assert report.candidate_bytes == 12
    assert counts["paper"] == 1
    assert counts["llm_calls"] == 0
    assert counts["blob_bytes:pdf"] == 6
    assert counts["blob_bytes"] == 12
    assert counts["archive_bytes"] == 2
    assert counts["database_bytes"] == settings.database_path.stat().st_size
    assert counts["artifact_bytes"] == 1998
    assert counts["artifact_bytes:pdf"] == 999
    assert pdf.exists()
    assert {
        path: (path.stat().st_mtime_ns, path.read_bytes())
        for path in settings.root.rglob("*")
        if path.is_file()
    } == before


@pytest.mark.parametrize("protected", [False, True])
def test_translated_pdf_artifacts_follow_source_retention_and_protection(settings, protected):
    add_paper(settings, tier="must_read" if protected else None)
    key = f"translated/fingerprint/{PDF}.bilingual.pdf"
    path = add_blob(settings, key, "translated_pdf", digest=hashlib.sha256(b"export").hexdigest())
    assert storage_stats(settings)["artifact_translated_pdf"] == 1
    report = run_gc(settings, now=NOW)
    assert (key in keys(report.candidates)) is not protected
    applied = run_gc(settings, dry_run=False, now=NOW)
    assert (key in keys(applied.deleted)) is not protected
    assert path.exists() is protected


@pytest.mark.parametrize("pinned", [False, True])
def test_kept_translated_pdf_keeps_old_source_downloadable(settings, pinned):
    add_paper(settings)
    source = add_blob(settings, pdf_key(PDF), "pdf")
    document = add_blob(settings, DOC_KEY, "doc")
    key = f"translated/fingerprint/{PDF}.translated.pdf"
    translated = add_blob(
        settings,
        key,
        "translated_pdf",
        digest=hashlib.sha256(b"export").hexdigest(),
        pinned=pinned,
        at=OLD if pinned else NOW.isoformat(),
    )
    assert pdf_key(PDF) not in keys(run_gc(settings, now=NOW).candidates)
    assert DOC_KEY not in keys(run_gc(settings, now=NOW).candidates)
    applied = run_gc(settings, dry_run=False, now=NOW)
    assert pdf_key(PDF) not in keys(applied.deleted)
    assert source.read_bytes() == b"stored" and translated.read_bytes() == b"stored"
    assert document.read_bytes() == b"stored"


def test_execute_clears_expired_refs_without_deleting_research_facts(settings):
    add_paper(settings)
    pdf = add_blob(settings, pdf_key(PDF), "pdf")
    doc = add_blob(settings, DOC_KEY, "doc")
    raw = add_blob(settings, RAW_KEY, "parser_raw")
    write(
        settings,
        "INSERT INTO extraction(paper_id,input_hash,extractor_version,data,created_at) "
        "VALUES ('paper','input','v1','{}',?)",
        (OLD,),
    )
    report = run_gc(settings, dry_run=False, now=NOW)
    assert not report.failures
    assert report.deleted_bytes == 18
    assert not any(path.exists() for path in (pdf, doc, raw))
    assert read(settings, "SELECT status,pdf_sha256,doc_key FROM fulltext") == [
        ("unavailable", None, None)
    ]
    assert read(settings, "SELECT count(*) FROM artifact") == [(0,)]
    assert storage_stats(settings)["extraction"] == 1
    assert storage_stats(settings)["assessment"] == 1
    assert not run_gc(settings, dry_run=False, now=NOW).deleted


@pytest.mark.parametrize(
    ("tier", "license_basis", "days", "expected"),
    [
        ("drop", "open", 29, set()),
        ("drop", "open", 30, set()),
        ("drop", "open", 90, {"doc"}),
        ("digest", "open", 179, {"doc"}),
        ("digest", "open", 180, {"pdf", "doc"}),
        ("must_read", "open", 300, set()),
        (None, "open", 300, {"pdf", "doc"}),
        (None, "user_supplied", 89, set()),
        (None, "user_supplied", 90, {"doc"}),
        ("drop", "subscribed", 89, set()),
    ],
)
def test_policy_boundaries(settings, tier, license_basis, days, expected):
    at = (NOW - timedelta(days=days)).isoformat()
    add_paper(settings, tier=tier, license_basis=license_basis, at=at)
    add_blob(settings, pdf_key(PDF), "pdf", at=at)
    add_blob(settings, DOC_KEY, "doc", at=at)
    assert {item.kind for item in run_gc(settings, now=NOW).candidates} == expected


@pytest.mark.parametrize("protection", ["library", "tier", "pinned", "new_owner"])
def test_shared_artifacts_follow_the_strongest_protection(settings, protection):
    add_paper(settings)
    add_paper(
        settings,
        "other",
        tier="must_read" if protection == "tier" else "drop",
        at=NOW.isoformat() if protection == "new_owner" else OLD,
    )
    if protection == "library":
        write(
            settings,
            "INSERT INTO library_entry (paper_id,library,item_key,created,saved_at) "
            "VALUES ('other','zotero','item',1,?)",
            (OLD,),
        )
    pdf = add_blob(settings, pdf_key(PDF), "pdf", pinned=protection == "pinned")
    doc = add_blob(settings, DOC_KEY, "doc", pinned=protection == "pinned")
    assert not run_gc(settings, dry_run=False, now=NOW).candidates
    assert pdf.exists() and doc.exists()


def test_translated_pdf_and_parent_remain_linked_until_both_expire(settings):
    add_paper(settings)
    pdf = add_blob(settings, pdf_key(PDF), "pdf")
    translated = add_blob(
        settings, f"translated/{PDF[:2]}/{PDF[2:4]}/{PDF}.zh.pdf", "translated", at=NOW.isoformat()
    )
    assert not run_gc(settings, dry_run=False, now=NOW).candidates
    assert pdf.exists() and translated.exists()
    report = run_gc(settings, dry_run=False, now=NOW + timedelta(days=180))
    assert {item.kind for item in report.deleted} == {"pdf", "translated"}


@pytest.mark.parametrize("status", ["pending", "dead"])
def test_pending_and_retryable_jobs_protect_shared_inputs(settings, status):
    add_paper(settings)
    add_paper(settings, "other")
    add_blob(settings, pdf_key(PDF), "pdf")
    add_blob(settings, DOC_KEY, "doc")
    add_blob(settings, RAW_KEY, "parser_raw")
    add_job(settings, '{"context":{"input_paper_ids":["other"]}}', status=status)
    assert not run_gc(settings, now=NOW).candidates
    write(settings, "UPDATE job SET status='done'")
    assert len(run_gc(settings, now=NOW).candidates) == 3


def test_execute_replans_after_preview_and_excludes_running_workers(settings):
    add_paper(settings)
    pdf = add_blob(settings, pdf_key(PDF), "pdf")
    with try_interactive_lock(settings) as acquired:
        assert acquired
        assert run_gc(settings, now=NOW).candidates
        with pytest.raises(GCBusy):
            run_gc(settings, dry_run=False, now=NOW)
    add_job(settings, '{"paper_id":"paper"}')
    assert not run_gc(settings, dry_run=False, now=NOW).deleted
    assert pdf.exists()


def test_late_job_keeps_a_detached_blob_readable_until_the_job_finishes(settings, monkeypatch):
    add_paper(settings)
    pdf = add_blob(settings, pdf_key(PDF), "pdf")
    original = SqlRetentionRepo.atomic
    calls = 0

    def atomic(repo):
        nonlocal calls
        calls += 1
        if calls == 2:
            add_job(settings, '{"paper_id":"paper"}')
        return original(repo)

    monkeypatch.setattr(SqlRetentionRepo, "atomic", atomic)
    report = run_gc(settings, dry_run=False, now=NOW)
    assert report.failures and not report.deleted and pdf.exists()
    write(settings, "UPDATE job SET status='done'")
    assert run_gc(settings, dry_run=False, now=NOW).deleted
    assert not pdf.exists()


def test_failed_unlink_leaves_a_retriable_artifact_record(settings, monkeypatch):
    add_paper(settings)
    pdf = add_blob(settings, pdf_key(PDF), "pdf")

    def denied(*_args):
        raise PermissionError("denied")

    with monkeypatch.context() as patch:
        patch.setattr(LocalBlobStore, "delete", denied)
        result = run_gc(settings, dry_run=False, now=NOW)
    assert result.failures == ((pdf_key(PDF), "denied"),)
    assert read(settings, "SELECT pdf_sha256 FROM fulltext") == [(None,)]
    assert pdf.exists()
    assert run_gc(settings, dry_run=False, now=NOW).deleted
    assert not pdf.exists()


def test_capture_references_and_unsafe_blob_paths_are_never_removed(settings, tmp_path):
    add_paper(settings)
    pdf = add_blob(settings, pdf_key(PDF), "pdf")
    raw = add_blob(settings, RAW_KEY, "parser_raw")
    write(
        settings,
        "INSERT INTO source_capture_attempt"
        "(id,source,query,query_hash,purpose,owner,started_at,started_us,status) "
        "VALUES ('capture','source','{}','query','discover','{}',?,0,'started')",
        (OLD,),
    )
    write(
        settings,
        "INSERT INTO source_capture_input(attempt_id,position,kind,blob_key,sha256,size) "
        "VALUES ('capture',0,'raw',?,?,6)",
        (RAW_KEY, PDF),
    )
    target = tmp_path / "other-file"
    target.write_bytes(b"protected")
    pdf.unlink()
    pdf.symlink_to(target)
    report = run_gc(settings, dry_run=False, now=NOW)
    assert not report.deleted and report.failures
    assert target.read_bytes() == b"protected" and raw.exists()
    assert read(settings, "SELECT pdf_sha256 FROM fulltext") == [(PDF,)]


def test_read_only_database_sees_committed_wal_and_refuses_writes(settings):
    with closing(sqlite3.connect(settings.database_path)) as writer:
        writer.execute("PRAGMA journal_mode=WAL")
        writer.execute(
            "INSERT INTO source_cursor (source,query_hash,updated_at) VALUES ('source','key',?)",
            (OLD,),
        )
        writer.commit()
        db = Database(settings.database_url, read_only=True)
        try:
            assert db.fetch(text("SELECT source FROM source_cursor"))[0][0] == "source"
            with pytest.raises(OperationalError, match="readonly"):
                db.write(text("DELETE FROM source_cursor"))
        finally:
            db.dispose()


def test_missing_database_preview_creates_no_directory(config_dir):
    settings = load_config(config_dir)
    with pytest.raises(ConfigError, match="数据库不存在"):
        run_gc(settings, now=NOW)
    assert not settings.database_path.parent.exists()


def test_read_settings_skips_provider_and_source_files(config_dir):
    (config_dir / "sources.yaml").unlink()
    (config_dir / "llm.yaml").write_text("[", encoding="utf-8")
    settings = load_read_settings(config_dir)
    assert settings.database_path == config_dir.parent / "db/store.db"
    assert settings.app.timezone == "UTC"
    assert settings.topics == settings.rubrics == {}


def test_retention_validates_policy_and_allows_permanent_storage(config_dir):
    path = config_dir / "retention.yaml"
    path.write_text("pdf_days: null\n", encoding="utf-8")
    assert load_config(config_dir).retention.pdf_days is None
    path.write_text("pdf_days: true\n", encoding="utf-8")
    with pytest.raises(ConfigError, match=r"retention\.yaml"):
        load_config(config_dir)


def test_preview_does_not_acquire_run_lock(settings):
    with try_run_lock(settings) as acquired:
        assert acquired
        assert run_gc(settings, now=NOW).dry_run


def test_explicit_policy_fields_and_overlay_control_raw_and_artifacts(settings):
    config = settings.settings_dir
    (config / "retention.yaml").write_text(
        "principle_gif_days: 24\n"
        "raw_days: 20\nparser_raw_days: 21\npdf_days: 22\ndoc_days: 23\n"
        "keep_must_read: true\nkeep_library_entries: true\n",
        encoding="utf-8",
    )
    loaded = load_read_settings(config)
    assert loaded.retention.model_dump() == {
        "principle_gif_days": 24,
        "raw_days": 20,
        "parser_raw_days": 21,
        "pdf_days": 22,
        "doc_days": 23,
        "keep_must_read": True,
        "keep_library_entries": True,
    }
    (config / "retention.local.yaml").write_text("raw_days: 2\npdf_days: 2\n", encoding="utf-8")
    at = (NOW - timedelta(days=3)).isoformat()
    add_paper(settings, at=at)
    pdf = add_blob(settings, pdf_key(PDF), "pdf", at=at)
    doc = add_blob(settings, DOC_KEY, "doc", at=at)
    raw = settings.path(settings.app.blob_root) / "raw/source/response.zst"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(b"raw")
    timestamp = (NOW - timedelta(days=3)).timestamp()
    os.utime(raw, (timestamp, timestamp))
    before = settings.database_path.read_bytes()
    preview = run_gc(loaded, now=NOW)
    assert keys(preview.candidates) == {pdf_key(PDF), "raw/source/response.zst"}
    assert settings.database_path.read_bytes() == before
    assert raw.exists() and pdf.exists() and doc.exists()
    report = run_gc(loaded, now=NOW, dry_run=False)
    assert keys(report.deleted) == keys(preview.candidates)
    assert not raw.exists() and not pdf.exists() and doc.exists()


@pytest.mark.parametrize("flag", ["keep_must_read", "keep_library_entries"])
@pytest.mark.parametrize("value", ["false", "0", "1", '"true"'])
def test_protection_flags_cannot_be_disabled_or_coerced(settings, flag, value):
    add_paper(settings, tier="must_read")
    add_paper(settings, "library")
    write(
        settings,
        "INSERT INTO library_entry(paper_id,library,item_key,created,saved_at) "
        "VALUES ('library','zotero','key',1,?)",
        (OLD,),
    )
    pdf = add_blob(settings, pdf_key(PDF), "pdf")
    assert not run_gc(settings, now=NOW).candidates
    policy = settings.settings_dir / "retention.yaml"
    policy.write_text(f"{flag}: {value}\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="安全保护必须为 true"):
        run_gc(load_read_settings(settings.settings_dir), now=NOW, dry_run=False)
    with pytest.raises(ConfigError, match="安全保护必须为 true"):
        load_config(settings.settings_dir)
    assert pdf.exists()


@pytest.mark.parametrize("protection", ["must_read", "library"])
def test_raw_sighting_of_any_protected_owner_prevents_shared_blob_deletion(settings, protection):
    add_paper(settings)
    add_paper(settings, "protected", tier="must_read" if protection == "must_read" else "drop")
    if protection == "library":
        write(
            settings,
            "INSERT INTO library_entry(paper_id,library,item_key,created,saved_at) "
            "VALUES ('protected','zotero','key',1,?)",
            (OLD,),
        )
    raw = settings.path(settings.app.blob_root) / "raw/source/shared.zst"
    raw.parent.mkdir(parents=True)
    raw.write_bytes(b"raw")
    timestamp = (NOW - timedelta(days=300)).timestamp()
    os.utime(raw, (timestamp, timestamp))
    for paper_id in ("paper", "protected"):
        write(
            settings,
            "INSERT INTO sighting(paper_id,source,query_hash,raw_key,first_seen_at,last_seen_at) "
            "VALUES (?,'source','q','raw/source/shared.zst',?,?)",
            (paper_id, OLD, OLD),
        )
    assert not run_gc(settings, now=NOW, dry_run=False).candidates
    assert raw.exists()
    assert read(settings, "SELECT count(*) FROM sighting WHERE raw_key IS NOT NULL") == [(2,)]


def test_raw_expiry_preserves_capture_inputs_and_updates_only_sighting_pointer(settings):
    add_paper(settings)
    root = settings.path(settings.app.blob_root)
    for key in ("raw/source/old.zst", "raw/source/new.zst", "source_inputs/capture/old.zst"):
        path = root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"raw")
        stamp = NOW if "new" in key else NOW - timedelta(days=40)
        os.utime(path, (stamp.timestamp(), stamp.timestamp()))
    write(
        settings,
        "INSERT INTO sighting(paper_id,source,query_hash,raw_key,first_seen_at,last_seen_at) "
        "VALUES ('paper','source','q','raw/source/old.zst',?,?)",
        (OLD, OLD),
    )
    report = run_gc(settings, now=NOW, dry_run=False)
    assert keys(report.deleted) == {"raw/source/old.zst"}
    assert (root / "raw/source/new.zst").exists()
    assert (root / "source_inputs/capture/old.zst").exists()
    assert read(settings, "SELECT raw_key FROM sighting") == [(None,)]
    assert read(settings, "SELECT count(*) FROM paper") == [(1,)]


def test_store_stats_exposes_metadata_bytes_and_logical_database_size(settings):
    add_blob(settings, pdf_key(PDF), "pdf")
    add_blob(settings, DOC_KEY, "doc")
    store = SqlStore(settings.database_url, read_only=True)
    try:
        stats = store.stats()
    finally:
        store.dispose()
    assert stats["artifact_bytes"] == 1998
    assert stats["artifact_bytes:pdf"] == stats["artifact_bytes:doc"] == 999
    assert stats["artifact_pdf"] == stats["artifact_doc"] == 1
    assert stats["database_bytes"] > 0
    assert stats["database_bytes"] == settings.database_path.stat().st_size
