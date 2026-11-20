"""开放载体快照：迁移 0034、按 ISSN-L 只保留最新、批量查找和同步范围。"""

from dataclasses import asdict

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.runtime.migration import MigrationContext
from sqlalchemy import create_engine, event, text
from sqlalchemy.exc import IntegrityError

from litgleaner.application.stages.discover import resolve_record
from litgleaner.domain.paper import SourceRecord
from litgleaner.domain.reading import NewAnnotation
from litgleaner.domain.venues import OpenVenueRecord
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.migrate import alembic_config, upgrade_database
from litgleaner.infra.db.schema import metadata
from litgleaner.infra.db.schema_rules import include_schema_object
from litgleaner.infra.db.store import SqlStore
from litgleaner.ports.venues import SnapshotStats

NOW = "2026-11-20T00:00:00+00:00"


def record(issn_l="0028-0836", issns=("0028-0836", "1476-4687"), fetched_at=NOW, **changes):
    return OpenVenueRecord(
        issn_l=issn_l,
        issns=issns,
        display_name=changes.pop("display_name", "Nature"),
        source="Directory",
        fetched_at=fetched_at,
        **changes,
    )


@pytest.fixture
def store(tmp_path):
    url = f"sqlite:///{tmp_path / 'venues.db'}"
    upgrade_database(url)
    sql = SqlStore(url)
    yield sql
    sql.dispose()


def test_migration_round_trip_and_metadata(tmp_path):
    url = f"sqlite:///{tmp_path / 'm.db'}"
    config = alembic_config(url)
    command.upgrade(config, "0033")
    command.upgrade(config, "0034")
    db = Database(url)
    try:
        with pytest.raises(IntegrityError):
            db.write(
                text(
                    "INSERT INTO venue_snapshot(issn_l,issns,source,fetched_at) "
                    "VALUES ('0028-0836','{}','Directory','t')"
                )
            )
        command.downgrade(config, "0033")
        tables = db.fetch(text("SELECT name FROM sqlite_master WHERE name='venue_snapshot'"))
        assert tables == []
        command.upgrade(config, "head")
    finally:
        db.dispose()
    engine = create_engine(url)
    with engine.connect() as connection:
        context = MigrationContext.configure(
            connection, opts={"include_object": include_schema_object}
        )
        assert compare_metadata(context, metadata) == []
    engine.dispose()


def test_save_upserts_by_linking_issn_and_lookup_matches_any_issn(store):
    store.venues.save((record(h_index=1),))
    store.venues.save((record(h_index=2, fetched_at="2026-11-21T00:00:00+00:00"),))
    found = store.venues.lookup(("1476-4687", "0028-0836", "2041-1723"))
    assert set(found) == {"1476-4687", "0028-0836"}
    assert found["1476-4687"].h_index == 2
    assert store.venues.stats() == SnapshotStats(1, "2026-11-21T00:00:00+00:00")
    assert store.venues.lookup(()) == {}


def test_save_replaces_rows_whose_linking_issn_moved(store):
    store.venues.save((record(issn_l="1476-4687", issns=("1476-4687",)),))
    store.venues.save((record(),))
    assert store.venues.stats().venues == 1
    assert store.venues.lookup(("1476-4687",))["1476-4687"].issn_l == "0028-0836"


def test_fresh_issns_cover_every_issn_of_recent_rows(store):
    store.venues.save(
        (
            record(fetched_at="2026-10-01T00:00:00+00:00"),
            record(issn_l="2041-1723", issns=("2041-1723",), fetched_at=NOW),
        )
    )
    assert store.venues.fresh_issns("2026-11-01T00:00:00+00:00") == frozenset({"2041-1723"})
    assert store.venues.fresh_issns("2026-09-01T00:00:00+00:00") == frozenset(
        {"0028-0836", "1476-4687", "2041-1723"}
    )


def test_issns_in_use_are_library_and_scored_papers_only(store):
    def add(title, issn):
        return resolve_record(store.papers, SourceRecord(title=title, issn=issn), NOW)

    noted = add("Noted", "0028-0836")
    queued = add("Queued", "1476-4687")
    add("Untouched", "2041-1723")
    add("No issn", None)
    store.reader.add_annotation(NewAnnotation(noted, "note", 0, None, None, "笔记"), NOW)
    store.reader.set_state(queued, "queued", None, NOW)
    assert sorted(store.venues.issns_in_use()) == ["0028-0836", "1476-4687"]


def test_lookup_is_one_statement_regardless_of_issn_count(store):
    store.venues.save((record(),))
    engine = store._db._engine
    statements = []

    def count(**values):
        statements.append(values["statement"])

    event.listen(engine, "before_cursor_execute", count, named=True)
    try:
        store.venues.lookup((*(f"{index:04d}-0000" for index in range(40)), "0028-0836"))
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert len(statements) == 1


def test_record_round_trip_keeps_all_fields(store):
    full = record(
        publisher="Nature Portfolio",
        is_in_doaj=False,
        is_core=True,
        h_index=1981,
        two_year_mean_citedness=21.53,
    )
    store.venues.save((full,))
    assert asdict(store.venues.stats()) == {"venues": 1, "latest_fetched_at": NOW}
    assert store.venues.lookup(("0028-0836",))["0028-0836"] == full
