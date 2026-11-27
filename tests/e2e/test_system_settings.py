import shutil
from dataclasses import replace
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from litgleaner import cli_shared
from litgleaner.adapters.embeddings import fastembed
from litgleaner.adapters.parsers.pdf_text import PdfTextParser
from litgleaner.infra.config import LoadedConfig, load_config
from litgleaner.infra.run_lock import try_run_lock
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from litgleaner.service import ModelRuntime
from tests.e2e.conftest import Harness, copy_checked_in_config, paper
from tests.e2e.test_model_settings import MemorySecrets

ROOT = Path(__file__).parents[2]


def _client(
    harness: Harness, config: LoadedConfig | None = None
) -> tuple[TestClient, ModelRuntime]:
    runtime = ModelRuntime(
        config or load_config(harness.root / "config"), harness.ctx, MemorySecrets()
    )
    app = create_app(
        harness.ctx,
        LocalSecurity(48155, launch_token="sys-test"),
        None,
        context_provider=runtime.snapshot,
        model_settings=runtime,
        topic_settings=runtime,
        system_settings=runtime,
    )
    client = TestClient(app, base_url="http://127.0.0.1:48155")
    client.get("/launch", params={"token": "sys-test"})
    client.headers["X-CSRF-Token"] = client.get("/api/session").json()["csrf_token"]
    return client, runtime


def test_source_settings_toggle_validates_credentials_and_rss_and_persists(harness: Harness):
    harness.edit_yaml(
        "sources.yaml",
        lambda d: d["sources"].update(
            arxiv={"adapter": "arxiv", "enabled": False},
            core={"adapter": "core", "enabled": False, "credentials_env": ["CORE_API_KEY"]},
            academic_rss={
                "adapter": "rss",
                "enabled": False,
                "options": {"feeds": [{"url": "https://example.org/rss.xml"}]},
            },
        ),
    )
    harness.rebuild()
    client, runtime = _client(harness)

    initial = client.get("/api/settings/sources").json()
    by_name = {item["name"]: item for item in initial["sources"]}
    assert by_name["arxiv"]["enabled"] is False
    assert by_name["arxiv"]["can_enable"] is True
    assert by_name["core"]["missing_credentials"] == ["CORE_API_KEY"]
    assert by_name["core"]["can_enable"] is False
    assert by_name["academic_rss"]["can_enable"] is False

    missing_key = client.put("/api/settings/sources", json={"enabled": {"core": True}})
    assert missing_key.status_code == 422
    assert "CORE_API_KEY" in missing_key.json()["detail"]
    assert "core" not in runtime.snapshot().sources

    bad_rss = client.put("/api/settings/sources", json={"enabled": {"academic_rss": True}})
    assert bad_rss.status_code == 422
    assert "sources.yaml" not in bad_rss.json()["detail"]

    updated = client.put("/api/settings/sources", json={"enabled": {"arxiv": True}})
    assert updated.status_code == 200
    assert "arxiv" in runtime.snapshot().sources
    saved = yaml.safe_load(
        (harness.root / "config" / "sources.local.yaml").read_text(encoding="utf-8")
    )
    assert saved["sources"]["arxiv"]["enabled"] is True


def test_embedding_settings_preview_and_lock_contention(harness: Harness):
    harness.write_papers([paper("Vector Paper", 5)])
    assert harness.run().ok
    client, _runtime = _client(harness)

    view = client.get("/api/settings/embeddings")
    assert view.status_code == 200
    assert view.json()["enabled"] is True

    config = load_config(harness.root / "config")
    with try_run_lock(config) as acquired:
        assert acquired
        locked = client.post("/api/settings/embeddings/reembed", json={})
        assert locked.status_code == 422
        assert "正在运行" in locked.json()["detail"]


def test_autostart_api_reads_and_updates_login_registration(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    with monkeypatch.context() as platform:
        platform.setattr("sys.platform", "darwin")
        platform.setattr(Path, "home", staticmethod(lambda: tmp_path))
        client, _runtime = _client(harness)
    route = "/api/settings/autostart"
    assert client.get(route).json() == {
        "supported": True,
        "enabled": False,
        "platform": "darwin",
        "reason": None,
    }
    csrf = client.headers.pop("X-CSRF-Token")
    assert client.put(route, json={"enabled": True}).status_code == 403
    client.headers["X-CSRF-Token"] = csrf
    assert client.put(route, json={"enabled": "yes"}).status_code == 422
    assert client.put(route, json={"enabled": True}).json()["enabled"] is True
    assert client.get(route).json()["enabled"] is True
    assert len(list((tmp_path / "Library" / "LaunchAgents").glob("*.plist"))) == 1
    assert client.put(route, json={"enabled": False}).json()["enabled"] is False
    assert not list((tmp_path / "Library" / "LaunchAgents").glob("*.plist"))
    assert _runtime.autostart_view().enabled is False
    assert _runtime.save_autostart(False).enabled is False


def test_autostart_without_system_settings_reports_unavailable(harness: Harness):
    client, _runtime = _client(harness)
    client.app.state.system_settings = None
    response = client.get("/api/settings/autostart")
    assert response.status_code == 200
    assert response.json()["reason"] == "unavailable"
    assert response.json()["supported"] is False


@pytest.mark.parametrize("bundled", [False, True])
@pytest.mark.parametrize("bundle_dir", [False, True])
def test_embedding_runtime_distinguishes_missing_dependency_from_model_download(
    harness: Harness, monkeypatch: pytest.MonkeyPatch, bundled: bool, bundle_dir: bool
):
    config = load_config(harness.root / "config")
    if bundled:
        monkeypatch.setenv("LITGLEANER_BUNDLED_EMBEDDINGS", "1")
    else:
        monkeypatch.delenv("LITGLEANER_BUNDLED_EMBEDDINGS", raising=False)
    if bundle_dir:
        config = replace(config, bundle_dir=harness.root / "bundle")
    client, _runtime = _client(harness, config)
    monkeypatch.setattr(fastembed._RUNTIME, "loaded", None)
    monkeypatch.setattr(fastembed, "_runtime_version", lambda: None)

    def unexpected_sdk():
        pytest.fail("Embedding settings must never import the SDK")

    monkeypatch.setattr(fastembed, "_sdk", unexpected_sdk)
    route = "/api/settings/embeddings"
    missing = client.get(route).json()
    assert missing["enabled"] is True
    assert missing["available"] is False
    assert missing["runtime_installed"] is False
    assert missing["bundled"] is bundled
    assert missing["reason"] == "缺少 memory 可选依赖，请先安装后执行本地重算"
    blocked = client.post(f"{route}/reembed", json={})
    assert blocked.status_code == 422
    assert blocked.json()["detail"] == (
        "embedding_runtime_not_included" if bundled else "embedding_runtime_missing"
    )

    monkeypatch.setattr(fastembed, "_runtime_version", lambda: "test")
    unprepared = client.get(route).json()
    assert unprepared["available"] is False
    assert unprepared["runtime_installed"] is True
    assert "尚未准备" in unprepared["reason"]


def test_serve_context_boots_clean_repo_config_without_api_keys_or_manual_upgrade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    copy_checked_in_config(tmp_path / "config")
    shutil.copytree(ROOT / "prompts", tmp_path / "prompts")
    empty_home = tmp_path / "empty_home"
    empty_home.mkdir()
    for name in ("MINERU_API_TOKEN", "COMPAT_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("HOME", str(empty_home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(Path, "home", staticmethod(lambda: empty_home))
    monkeypatch.setattr(
        "litgleaner.bootstrap_args.SystemSecretStore.get", lambda _self, _name: None
    )

    loaded, ctx = cli_shared.serve_context_or_exit(tmp_path / "config")
    try:
        assert loaded.database_path.is_file()
        assert isinstance(ctx.parser, PdfTextParser)
        assert "zotero" not in ctx.sources
        assert all(provider.name != "zotero" for provider in ctx.fulltext)
        assert ctx.llm.routes == {}
    finally:
        ctx.store.dispose()
