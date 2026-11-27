from dataclasses import replace

import pytest
import yaml
from fastapi.testclient import TestClient

from litgleaner.infra.config import load_config
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.e2e.test_model_settings import BASE, connected

LANGUAGE = "/api/settings/language"


def test_language_endpoint_hot_swaps_and_reloads_overlay(harness):
    directory = harness.root / "config"
    base = directory / "app.yaml"
    original = base.read_bytes()
    path = directory / "app.local.yaml"
    path.write_text("jobs:\n  max_attempts: 7\n", encoding="utf-8")
    ui = connected(harness)
    with ui.client as client:
        before = ui.runtime.snapshot()
        assert client.get(LANGUAGE).json() == {"ui": "zh-CN", "reading": "zh-CN"}
        request = {"ui": "en", "reading": "JA"}
        assert client.put(LANGUAGE, json=request, headers={"X-CSRF-Token": ""}).status_code == 403
        response = client.put(LANGUAGE, json=request)
        assert response.status_code == 200 and response.json() == {"ui": "en", "reading": "ja"}
        assert client.get(LANGUAGE).json() == response.json()
        after = ui.runtime.snapshot()
        assert after.settings == replace(before.settings, ui_language="en", reading_language="ja")
        assert after.llm is before.llm and after.store is before.store
    assert base.read_bytes() == original
    assert yaml.safe_load(path.read_bytes()) == {
        "language": {"ui": "en", "reading": "ja"},
        "jobs": {"max_attempts": 7},
    }
    reloaded = load_config(directory).app
    assert (reloaded.language.ui, reloaded.language.reading, reloaded.jobs.max_attempts) == (
        "en",
        "ja",
        7,
    )
    assert harness.rebuild().settings.reading_language == "ja"


@pytest.mark.parametrize(
    "payload,detail",
    [
        ({"ui": "fr", "reading": "fr"}, "language_ui_invalid"),
        ({"ui": None, "reading": "fr"}, "language_ui_invalid"),
        ({"ui": "en", "reading": "bad_lang"}, "language_reading_invalid"),
        ({"ui": "en", "reading": 17}, "language_reading_invalid"),
    ],
)
def test_language_endpoint_uses_stable_errors_and_no_writes(harness, payload, detail):
    ui = connected(harness)
    with ui.client as client:
        before = ui.runtime.snapshot()
        response = client.put(LANGUAGE, json=payload)
        assert response.status_code == 422 and response.json()["detail"] == detail
        assert ui.runtime.snapshot() is before
    assert not (harness.root / "config" / "app.local.yaml").exists()


def test_language_get_uses_request_context_without_settings_manager(harness):
    ctx = replace(harness.ctx, settings=replace(harness.ctx.settings, reading_language="fr"))
    app = create_app(ctx, LocalSecurity(48129, launch_token="test"), None)
    with TestClient(app, base_url=BASE) as client:
        client.get("/launch?token=test")
        assert client.get(LANGUAGE).json() == {"ui": ctx.settings.ui_language, "reading": "fr"}
