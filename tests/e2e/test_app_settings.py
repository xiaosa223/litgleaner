import json
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path

import httpx
import pytest
import yaml
from typer.testing import CliRunner

from litgleaner import service_models
from litgleaner.adapters.llm import acp_presets
from litgleaner.adapters.llm.local_agent import LocalAgentInfo
from litgleaner.cli import app
from litgleaner.cli_shared import DEFAULT_CONFIG, load_or_exit
from litgleaner.domain.errors import InvalidRequest
from litgleaner.infra.app_settings import LocalAppPreferences
from litgleaner.infra.config import load_config
from litgleaner.infra.data_dir_settings import DataDirSettings, resolve_configured_data_dir
from litgleaner.infra.db.backup import create_snapshot
from litgleaner.infra.run_lock import try_interactive_lock, try_run_lock
from litgleaner.infra.update_check import UpdateCheck
from litgleaner.ports.llm import LLMRequest
from tests.e2e.conftest import Harness
from tests.e2e.test_system_settings import _client


@pytest.fixture(autouse=True)
def isolated_pointer(tmp_path, monkeypatch):
    monkeypatch.setenv("LITGLEANER_APP_DATA_DIR", str(tmp_path / "os-app-data"))


def test_version_routes_opt_in_strict_body_and_persistence(harness: Harness):
    client, _runtime = _client(harness)
    config = load_config(harness.root / "config")
    calls = []

    def release(request):
        calls.append(request)
        return httpx.Response(
            200,
            json={
                "tag_name": "v0.2.0",
                "html_url": "https://github.com/xiaosa223/litgleaner/releases/tag/v0.2.0",
            },
        )

    checker = UpdateCheck(config.settings_dir, transport=httpx.MockTransport(release))
    client.app.state.app_preferences = LocalAppPreferences(config, update_check=checker)
    assert client.get("/api/settings/version?refresh=true").json()["check_enabled"] is False
    assert not calls
    assert client.put("/api/settings/version", json={"check_enabled": "true"}).status_code == 422
    enabled = client.put("/api/settings/version", json={"check_enabled": True})
    assert enabled.status_code == 200 and enabled.json()["update_available"]
    assert load_config(config.settings_dir).app.update_check.enabled is True
    client.get("/api/settings/version")
    assert len(calls) == 1
    client.get("/api/settings/version?refresh=true")
    assert len(calls) == 2
    assert client.put("/api/settings/version", json={"check_enabled": False}).status_code == 200


def test_unavailable_settings_return_clear_error_not_crash(harness: Harness):
    client, _runtime = _client(harness)
    assert client.get("/api/settings/version").status_code == 422
    assert client.get("/api/settings/data-dir").status_code == 422


def test_data_directory_routes_copy_live_wal_and_publish_pointer(harness: Harness, tmp_path):
    config = load_config(harness.root / "config")
    blob = config.path(config.app.blob_root) / "folder/file.bin"
    blob.parent.mkdir(parents=True, exist_ok=True)
    blob.write_bytes(b"paper bytes")
    client, _runtime = _client(harness)
    client.app.state.app_preferences = LocalAppPreferences(config)
    current = client.get("/api/settings/data-dir").json()
    assert current["current_path"] == str(config.database_path.parent)
    assert current["configured_path"] is None
    target = tmp_path / "relocated"
    connection = sqlite3.connect(config.database_path)
    try:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("INSERT INTO source_cursor VALUES ('wal-copy', 'q', NULL, '2026-11-28')")
        connection.commit()
        response = client.put(
            "/api/settings/data-dir", json={"path": str(target), "copy_existing": True}
        )
    finally:
        connection.close()
    assert response.status_code == 200, response.text
    assert response.json()["restart_required"]
    assert resolve_configured_data_dir() == target
    assert (target / "blobs/folder/file.bin").read_bytes() == b"paper bytes"
    migrated = load_config(target / "config")
    assert migrated.database_path == target / config.database_path.name
    assert load_or_exit(DEFAULT_CONFIG).database_path == migrated.database_path
    assert load_or_exit(config.settings_dir).database_path == config.database_path
    with sqlite3.connect(migrated.database_path) as copy:
        assert (
            copy.execute("SELECT count(*) FROM source_cursor WHERE source='wal-copy'").fetchone()[0]
            == 1
        )
        assert copy.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    copy.close()
    assert response.json()["current_path"] == current["current_path"]


@pytest.mark.parametrize("value", ["", "relative/path", "/absolute/../ambiguous"])
def test_data_directory_invalid_paths_never_publish_pointer(harness: Harness, value):
    settings = DataDirSettings(load_config(harness.root / "config"))
    with pytest.raises(InvalidRequest):
        settings.save(value, copy_existing=False)
    assert resolve_configured_data_dir() is None


def test_data_directory_rejects_symlinks_bundle_and_copy_conflicts(harness: Harness, tmp_path):
    config = load_config(harness.root / "config")
    target = tmp_path / "existing"
    target.mkdir()
    link = tmp_path / "link"
    link.symlink_to(target, target_is_directory=True)
    settings = DataDirSettings(config)
    for path in (link, link / "child"):
        with pytest.raises(InvalidRequest, match="符号链接"):
            settings.save(str(path), copy_existing=False)
    bundled = DataDirSettings(replace(config, bundle_dir=target))
    with pytest.raises(InvalidRequest, match="安装包"):
        bundled.save(str(target / "child"), copy_existing=False)
    existing = target / "config/app.yaml"
    existing.parent.mkdir()
    existing.write_text("database: do-not-overwrite")
    with pytest.raises(InvalidRequest, match="未覆盖"):
        settings.save(str(target), copy_existing=True)
    assert existing.read_text() == "database: do-not-overwrite"
    assert resolve_configured_data_dir() is None


def test_data_directory_copy_false_creates_config_and_atomic_pointer(harness: Harness, tmp_path):
    target = tmp_path / "empty"
    settings = DataDirSettings(load_config(harness.root / "config"))
    view = settings.save(str(target), copy_existing=False)
    assert view.restart_required and (target / "config").is_dir()
    pointer = tmp_path / "os-app-data/litgleaner/data-dir.json"
    assert json.loads(pointer.read_text()) == {"data_dir": str(target)}
    assert list(pointer.parent.iterdir()) == [pointer]


@pytest.mark.parametrize("locker", [try_run_lock, try_interactive_lock])
def test_restore_cli_refuses_running_pipeline_or_serve(harness: Harness, locker):
    config = load_config(harness.root / "config")
    snapshot = create_snapshot(
        config.database_path, config.backup_dir, keep=14, now=harness.clock()
    ).path
    original = config.database_path.read_bytes()
    with locker(config) as acquired:
        assert acquired
        result = CliRunner().invoke(
            app, ["restore", "--apply", str(snapshot), "--config", str(config.settings_dir)]
        )
    assert result.exit_code == 1 and "正在运行" in result.output
    assert config.database_path.read_bytes() == original


def test_restore_cli_check_apply_and_missing_flags(harness: Harness):
    config = load_config(harness.root / "config")
    snapshot = create_snapshot(
        config.database_path, config.backup_dir, keep=14, now=harness.clock()
    ).path
    harness.ctx.store.dispose()
    runner = CliRunner()
    assert runner.invoke(app, ["restore", str(snapshot)]).exit_code == 2
    assert runner.invoke(app, ["restore", str(snapshot), "--check", "--apply"]).exit_code == 2
    assert runner.invoke(app, ["restore", str(snapshot), "--check"]).exit_code == 0
    result = runner.invoke(
        app, ["restore", str(snapshot), "--apply", "--config", str(config.settings_dir)]
    )
    assert result.exit_code == 0, result.output
    assert "恢复完成" in result.output
    assert list(config.backup_dir.glob("*-pre-restore.db"))


def test_update_setting_does_not_modify_base(harness: Harness):
    config = load_config(harness.root / "config")
    base = (config.settings_dir / "app.yaml").read_bytes()
    checker = UpdateCheck(
        config.settings_dir, transport=httpx.MockTransport(lambda _: httpx.Response(503))
    )
    checker.save(True)
    assert (config.settings_dir / "app.yaml").read_bytes() == base
    assert yaml.safe_load((config.settings_dir / "app.local.yaml").read_text()) == {
        "update_check": {"enabled": True}
    }


def test_update_and_language_settings_preserve_each_others_fields(harness: Harness):
    config = load_config(harness.root / "config")
    client, _runtime = _client(harness)
    checker = UpdateCheck(
        config.settings_dir, transport=httpx.MockTransport(lambda _: httpx.Response(503))
    )
    client.app.state.app_preferences = LocalAppPreferences(config, update_check=checker)
    assert client.put("/api/settings/version", json={"check_enabled": True}).status_code == 200
    assert (
        client.put("/api/settings/language", json={"ui": "en", "reading": "en"}).status_code == 200
    )
    assert client.put("/api/settings/version", json={"check_enabled": False}).status_code == 200
    saved = load_config(config.settings_dir)
    assert saved.app.language.ui == "en" and saved.app.update_check.enabled is False


def test_acp_settings_probe_selection_and_real_bootstrap(harness: Harness, tmp_path, monkeypatch):
    script = Path(__file__).parents[1] / "fixtures/acp/server.py"
    monkeypatch.setitem(
        acp_presets.PRESETS,
        "codex",
        (sys.executable, (str(script), "probe", str(tmp_path / "rpc.jsonl"))),
    )
    monkeypatch.setattr("litgleaner.adapters.llm.acp.process_environment", lambda _: {})
    agent = LocalAgentInfo("acp_codex", "Codex ACP", True, sys.executable, "1", True, "ready")
    monkeypatch.setattr(service_models, "discover_agents", lambda: (agent,))
    client, runtime = _client(harness)
    assert client.get("/api/settings/agents").json()["agents"][0]["id"] == "acp_codex"
    probe = client.post("/api/settings/agents/test", json={"agent": "acp_codex"})
    assert probe.json() == {"ok": True, "code": None}
    config = load_config(harness.root / "config")
    assert (config.database_path.parent / "acp-empty").is_dir()
    selected = client.put("/api/settings/agents", json={"selected": "acp_codex", "disabled": []})
    assert selected.status_code == 200, selected.text
    assert load_config(config.settings_dir).llm.local_agents.selected == "acp_codex"
    assert runtime.snapshot().llm.require_route("ask").llm.complete(
        LLMRequest("ask", "default", "system", "question", {"type": "object"})
    ).data == {"ok": True}


def test_unwritable_directory_keeps_existing_pointer(harness: Harness, tmp_path, monkeypatch):
    settings = DataDirSettings(load_config(harness.root / "config"))
    original = tmp_path / "first"
    settings.save(str(original), copy_existing=False)

    def deny(*args, **kwargs):
        raise PermissionError("not writable")

    monkeypatch.setattr("litgleaner.infra.data_dir_settings.tempfile.mkstemp", deny)
    with pytest.raises(InvalidRequest, match="不可写"):
        settings.save(str(tmp_path / "second"), copy_existing=False)
    assert resolve_configured_data_dir() == original


def test_data_directory_rejects_symlink_in_existing_target(harness: Harness, tmp_path):
    config = load_config(harness.root / "config")
    target = tmp_path / "new-root"
    target.mkdir()
    (target / "config").symlink_to(config.settings_dir, target_is_directory=True)
    with pytest.raises(InvalidRequest, match="符号链接"):
        DataDirSettings(config).save(str(target), copy_existing=True)
    assert resolve_configured_data_dir() is None
