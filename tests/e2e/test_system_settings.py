import shutil
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

from litgleaner.adapters.parsers.pdf_text import PdfTextParser
from litgleaner.bootstrap import build_context
from litgleaner.infra.config import load_config
from litgleaner.infra.run_lock import try_run_lock
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from litgleaner.service import ModelRuntime
from tests.e2e.conftest import Harness, paper
from tests.e2e.test_model_settings import MemorySecrets

ROOT = Path(__file__).parents[2]


def _client(harness: Harness) -> tuple[TestClient, ModelRuntime]:
    runtime = ModelRuntime(load_config(harness.root / "config"), harness.ctx, MemorySecrets())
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


def test_source_settings_toggle_hot_reloads_and_persists(harness: Harness):
    harness.edit_yaml(
        "sources.yaml",
        lambda d: d["sources"].update(
            arxiv={"adapter": "arxiv", "enabled": False},
            core={"adapter": "core", "enabled": False, "credentials_env": ["CORE_API_KEY"]},
        ),
    )
    harness.rebuild()
    client, runtime = _client(harness)

    initial = client.get("/api/settings/sources").json()
    by_name = {item["name"]: item for item in initial["sources"]}
    assert by_name["arxiv"]["enabled"] is False
    assert by_name["core"]["missing_credentials"] == ["CORE_API_KEY"]

    updated = client.put("/api/settings/sources", json={"enabled": {"arxiv": True}})
    assert updated.status_code == 200
    assert "arxiv" in runtime.snapshot().sources
    saved = yaml.safe_load((harness.root / "config" / "sources.yaml").read_text(encoding="utf-8"))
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


def test_bootstrap_falls_back_to_pdf_text_and_skips_missing_auto_zotero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    shutil.copytree(ROOT / "config", tmp_path / "config")
    shutil.copytree(ROOT / "prompts", tmp_path / "prompts")
    (tmp_path / "config" / "llm.yaml").unlink(missing_ok=True)
    empty_home = tmp_path / "empty_home"
    empty_home.mkdir()
    monkeypatch.delenv("MINERU_API_TOKEN", raising=False)
    monkeypatch.setenv("HOME", str(empty_home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    monkeypatch.setattr(Path, "home", staticmethod(lambda: empty_home))
    monkeypatch.setattr(
        "litgleaner.bootstrap_args.SystemSecretStore.get", lambda _self, _name: None
    )

    ctx = build_context(load_config(tmp_path / "config"))
    try:
        assert isinstance(ctx.parser, PdfTextParser)
        assert "zotero" not in ctx.sources
        assert all(provider.name != "zotero" for provider in ctx.fulltext)
    finally:
        ctx.store.dispose()
