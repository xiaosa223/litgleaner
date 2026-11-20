"""期刊开放指标同步：范围、批次、失败保留旧值、调度节奏、接口与读侧合并。"""

from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event
from typer.testing import CliRunner

from litgleaner.application import reader, venue_sync
from litgleaner.cli import app as cli_app
from litgleaner.domain.errors import InvalidRequest, RateLimited, TransientError
from litgleaner.domain.venues import OpenVenueRecord
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.e2e.conftest import Harness, paper

ISSNS = ("0028-0836", "2041-1723", "0162-8828")


class FakeDirectory:
    name = "Directory"
    batch_size = 2

    def __init__(self, fail=(), error=None):
        self.calls = []
        self.fail = set(fail)
        self.error = error or TransientError("连接目录失败")

    def lookup(self, issns, fetched_at):
        self.calls.append(issns)
        if self.fail & set(issns):
            raise self.error
        return tuple(
            OpenVenueRecord(
                issn_l=issn,
                issns=(issn,),
                display_name=f"Journal {issn}",
                h_index=len(self.calls),
                source=self.name,
                fetched_at=fetched_at,
            )
            for issn in issns
        )


def _papers(harness: Harness):
    harness.write_papers(
        [paper(f"Venue paper {index}", 4, issn=issn) for index, issn in enumerate(ISSNS)]
        + [paper("No venue paper", 4)]
    )
    assert harness.run().ok


def _with(harness: Harness, directory) -> None:
    harness.ctx = replace(harness.ctx, venue_directory=directory)


@pytest.fixture
def scored(harness: Harness):
    _papers(harness)
    directory = FakeDirectory()
    _with(harness, directory)
    return harness, directory


def test_sync_batches_in_use_issns_and_skips_recently_synced(scored):
    harness, directory = scored
    summary = venue_sync.sync(harness.ctx)
    assert sorted(issn for call in directory.calls for issn in call) == sorted(ISSNS)
    assert all(len(call) <= 2 for call in directory.calls)
    assert (summary.requested, summary.skipped, summary.updated) == (3, 0, 3)
    assert summary.failed == () and summary.errors == ()
    again = venue_sync.sync(harness.ctx)
    assert (again.requested, again.skipped, again.updated) == (0, 3, 0)
    assert len(directory.calls) == 2
    harness.clock.advance(days=31)
    calls = harness.llm_calls()
    assert venue_sync.sync(harness.ctx).updated == 3
    assert harness.llm_calls() == calls


def test_failed_batch_keeps_previous_values_and_reports_issns(scored):
    harness, _ = scored
    venue_sync.sync(harness.ctx)
    before = harness.ctx.store.venues.lookup(ISSNS)
    harness.clock.advance(days=31)
    _with(harness, FakeDirectory(fail={"0028-0836"}))
    summary = venue_sync.sync(harness.ctx)
    assert "0028-0836" in summary.failed and summary.errors == ("连接目录失败",)
    assert summary.updated == 3 - len(summary.failed)
    after = harness.ctx.store.venues.lookup(ISSNS)
    assert after["0028-0836"] == before["0028-0836"]
    status = venue_sync.status(harness.ctx)
    assert status.last_run == summary and status.venues == 3


def test_rate_limit_stops_remaining_batches(scored):
    harness, _ = scored
    directory = FakeDirectory(fail=set(ISSNS), error=RateLimited("限流", retry_after_seconds=60))
    _with(harness, directory)
    summary = venue_sync.sync(harness.ctx)
    assert len(directory.calls) == 1
    assert sorted(summary.failed) == sorted(ISSNS) and summary.updated == 0


def test_sync_requires_a_directory_and_due_check_follows_schedule(scored):
    harness, directory = scored
    with pytest.raises(InvalidRequest):
        venue_sync.sync(replace(harness.ctx, venue_directory=None))
    assert venue_sync.sync_if_due(replace(harness.ctx, venue_directory=None)) is None
    assert venue_sync.sync_if_due(harness.ctx).updated == 3
    harness.clock.advance(hours=2)
    assert venue_sync.sync_if_due(harness.ctx) is None
    harness.clock.advance(days=2)
    assert venue_sync.sync_if_due(harness.ctx) is None
    harness.clock.advance(days=29)
    assert venue_sync.sync_if_due(harness.ctx).updated == 3
    assert len(directory.calls) == 4


def _client(harness: Harness) -> TestClient:
    web = create_app(
        harness.ctx,
        LocalSecurity(48177, launch_token="venue-test"),
        None,
        context_provider=lambda: harness.ctx,
    )
    client = TestClient(web, base_url="http://127.0.0.1:48177")
    client.get("/launch", params={"token": "venue-test"})
    return client


def test_http_sync_status_and_publication_open_metrics(scored):
    harness, _ = scored
    with _client(harness) as client:
        status = client.get("/api/venues/sync").json()
        assert status["enabled"] is True and status["venues"] == 0
        assert status["last_synced_at"] is None and status["last_run"] is None
        assert client.post("/api/venues/sync").status_code == 403
        csrf = {"X-CSRF-Token": client.get("/api/session").json()["csrf_token"]}
        result = client.post("/api/venues/sync", headers=csrf)
        assert result.status_code == 200, result.text
        assert result.json()["updated"] == 3
        status = client.get("/api/venues/sync").json()
        assert status["venues"] == 3 and status["last_synced_at"] == harness.ctx.now_iso()
        assert status["source"] == "Directory" and status["last_run"]["updated"] == 3
        recommended = client.get("/api/recommendations").json()["items"]
        opened = {
            item["title"]: item["publication"] and item["publication"]["open"]
            for item in recommended
        }
        assert opened["No venue paper"] is None
        nature = opened["Venue paper 0"]
        assert nature["source"] == "Directory" and nature["issn_l"] == "0028-0836"
        assert nature["fetched_at"] == harness.ctx.now_iso()
        paper_id = next(i["paper_id"] for i in recommended if i["title"] == "Venue paper 1")
        detail = client.get(f"/api/papers/{paper_id}").json()["publication"]
        assert detail["name"] == "Journal 2041-1723" and detail["tier"] is None
        assert detail["open"]["issn_l"] == "2041-1723"
        harness.ctx.store.reader.set_state(paper_id, "queued", None, harness.ctx.now_iso())
        (item,) = client.get("/api/library").json()["items"]
        assert item["publication"]["open"]["issn_l"] == "2041-1723"
        inbox = client.get("/api/inbox").json()
        assert inbox["queued"][0]["publication"]["open"]["issn_l"] == "2041-1723"


def test_http_sync_without_directory_is_rejected(harness: Harness):
    with _client(harness) as client:
        assert client.get("/api/venues/sync").json()["enabled"] is False
        csrf = {"X-CSRF-Token": client.get("/api/session").json()["csrf_token"]}
        assert client.post("/api/venues/sync", headers=csrf).status_code == 422


@pytest.mark.parametrize("path", ["/api/recommendations", "/api/inbox", "/api/library"])
def test_list_endpoints_read_snapshots_in_one_query(scored, path):
    harness, _ = scored
    venue_sync.sync(harness.ctx)
    for item in reader.recommendation_page(harness.ctx, None, False, 50, 0).items:
        harness.ctx.store.reader.set_state(item.paper_id, "queued", None, harness.ctx.now_iso())
    engine = harness.ctx.store._db._engine
    statements = []

    def count(**values):
        statements.append(values["statement"])

    with _client(harness) as client:
        event.listen(engine, "before_cursor_execute", count, named=True)
        try:
            assert client.get(path).status_code == 200
        finally:
            event.remove(engine, "before_cursor_execute", count)
    assert sum("venue_snapshot" in statement for statement in statements) == 1


def test_cli_sync_reports_summary(scored, monkeypatch, tmp_path):
    harness, _ = scored
    monkeypatch.setattr("litgleaner.cli_shared.context_or_exit", lambda _path: harness.ctx)
    result = CliRunner().invoke(cli_app, ["venues", "sync", "--config", str(tmp_path)])
    assert result.exit_code == 0, result.output
    assert "更新 3" in result.output
    monkeypatch.setattr(
        "litgleaner.cli_shared.context_or_exit",
        lambda _path: replace(harness.ctx, venue_directory=None),
    )
    result = CliRunner().invoke(cli_app, ["venues", "sync", "--config", str(tmp_path)])
    assert result.exit_code == 1 and "未配置" in result.output
