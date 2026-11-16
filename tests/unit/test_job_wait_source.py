import pytest
from alembic import command
from sqlalchemy import create_engine, inspect, text

from litgleaner.infra.db.migrate import alembic_config, upgrade_database
from litgleaner.infra.db.store import SqlStore
from litgleaner.ports.store import JobSpec


@pytest.fixture
def store(tmp_path):
    url = f"sqlite:///{tmp_path / 'waiting.db'}"
    upgrade_database(url)
    result = SqlStore(url)
    yield result
    result._db.dispose()


def _waiting(store):
    store.jobs.enqueue(JobSpec("acquire:a", "acquire", {}), "2026-01-01")
    store.jobs.postpone(
        "acquire:a",
        "WaitingForWork: please login",
        "2026-01-03",
        "2026-01-01",
        wait_source="campus",
    )


def test_job_wait_source_roundtrips_in_get_due_and_progress(store):
    _waiting(store)
    store.jobs.clear_external_wait("acquire:a")
    assert store.jobs.get("acquire:a").wait_source == "campus"
    assert store.jobs.due("acquire", "2026-01-04")[0].wait_source == "campus"
    assert store.jobs.list_by_prefix("acquire:")[0].wait_source == "campus"
    assert store.jobs.get("acquire:a").last_error == "WaitingForWork: please login"


@pytest.mark.parametrize(
    "operation", ["done", "retry", "dead", "reopen", "postpone", "retry_dead", "enqueue"]
)
def test_job_wait_source_is_cleared_on_other_transitions(store, operation):
    _waiting(store)
    jobs = store.jobs
    if operation == "done":
        jobs.mark_done("acquire:a", "2026-01-02")
    elif operation == "retry":
        jobs.mark_retry("acquire:a", "broken", "2026-01-04", "2026-01-02")
    elif operation == "dead":
        jobs.mark_dead("acquire:a", "broken", "2026-01-02")
    elif operation == "reopen":
        jobs.reopen("acquire:a", "2026-01-02")
    elif operation == "postpone":
        jobs.postpone("acquire:a", "StillProcessing: queued", "2026-01-04", "2026-01-02")
    elif operation == "retry_dead":
        jobs.mark_dead("acquire:a", "broken", "2026-01-02")
        jobs.retry_dead("2026-01-02")
    else:
        jobs.mark_done("acquire:a", "2026-01-02")
        jobs.enqueue(JobSpec("acquire:a", "acquire", {}), "2026-01-02", reopen=True)
    assert jobs.get("acquire:a").wait_source is None


def test_job_wait_source_migration_upgrade_downgrade_preserves_jobs(tmp_path):
    url = f"sqlite:///{tmp_path / 'migration.db'}"
    config = alembic_config(url)
    command.upgrade(config, "0025")
    engine = create_engine(url)
    with engine.begin() as connection:
        connection.execute(
            text(
                "INSERT INTO job(key,stage,payload,status,attempts,"
                "next_run_at,created_at,updated_at) "
                "VALUES('a','acquire','{}','pending',0,'t','t','t')"
            )
        )
    assert "wait_source" not in {c["name"] for c in inspect(engine).get_columns("job")}
    command.upgrade(config, "0026")
    column = next(c for c in inspect(engine).get_columns("job") if c["name"] == "wait_source")
    assert column["nullable"]
    with engine.begin() as connection:
        assert (
            connection.execute(text("SELECT wait_source FROM job WHERE key='a'")).scalar_one()
            is None
        )
        connection.execute(text("UPDATE job SET wait_source='campus' WHERE key='a'"))
    command.downgrade(config, "0025")
    assert "wait_source" not in {c["name"] for c in inspect(engine).get_columns("job")}
    with engine.connect() as connection:
        assert (
            connection.execute(text("SELECT status FROM job WHERE key='a'")).scalar_one()
            == "pending"
        )
    command.upgrade(config, "0026")
    with engine.connect() as connection:
        assert (
            connection.execute(text("SELECT wait_source FROM job WHERE key='a'")).scalar_one()
            is None
        )
    engine.dispose()


def test_clear_wait_source_preserves_external_wait_clock_and_message(store):
    _waiting(store)
    before = store.jobs.get("acquire:a")
    store.jobs.clear_wait_source("acquire:a")
    after = store.jobs.get("acquire:a")
    assert after.wait_source is None
    assert after.first_deferred_at == before.first_deferred_at
    assert after.last_error == before.last_error
