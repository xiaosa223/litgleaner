import io
import shutil
import threading
from pathlib import Path

import pytest
import yaml
from tests.integration.test_model_settings import MemorySecrets
from typer.testing import CliRunner

from litgleaner import cli
from litgleaner.cli_shared import serve_context_or_exit
from litgleaner.ports.model_settings import ModelDraft
from litgleaner.service import Service, watch_stdin
from litgleaner.service_models import ModelRuntime

ROOT = Path(__file__).parents[2]


def _tracked_bundle(tmp_path: Path) -> Path:
    bundle = tmp_path / "bundle"
    config = bundle / "config"
    config.mkdir(parents=True)
    for name in ("app.yaml", "channels.yaml", "llm.yaml", "sources.yaml", "memory.yaml"):
        shutil.copy2(ROOT / "config" / name, config / name)
    for name in ("journals", "rubrics"):
        shutil.copytree(ROOT / "config" / name, config / name)
    shutil.copytree(ROOT / "prompts", bundle / "prompts")
    return bundle


def test_serve_launch_url_is_on_its_own_line(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
):
    class FakeService:
        launch_url = "http://127.0.0.1:43123/launch?token=test"

        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def start(self) -> None:
            pass

        def wait(self) -> None:
            pass

    monkeypatch.setattr(cli, "Service", FakeService)
    monkeypatch.setattr(
        cli.cli_shared, "serve_context_or_exit", lambda *_args, **_kwargs: (None, None)
    )
    monkeypatch.setattr(cli, "open_in_browser", lambda *_args: None)
    cli.serve(config=tmp_path / "config", open_browser=False)

    lines = capsys.readouterr().out.splitlines()
    assert lines[-1] == "http://127.0.0.1:43123/launch?token=test"


def test_tracked_bundle_seeds_and_builds_fresh_appdata(tmp_path: Path):
    bundle = _tracked_bundle(tmp_path)

    loaded, context = serve_context_or_exit(tmp_path / "appdata" / "config", bundle_dir=bundle)

    assert loaded.bundle_dir == bundle
    assert loaded.database_path == tmp_path / "appdata" / "data" / "litgleaner.db"
    assert loaded.database_path.is_file()
    assert context.store is not None
    context.store.dispose()


@pytest.mark.parametrize("via_env", [False, True])
def test_cli_passes_bundle_from_option_or_env(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, via_env: bool
):
    bundle = tmp_path / "bundle"
    received: list[Path | None] = []

    def load(_path: Path, *, bundle_dir: Path | None = None):
        received.append(bundle_dir)
        return None, None

    class FakeService:
        launch_url = "http://127.0.0.1:43123/launch?token=test"

        def __init__(self, *_args: object, **_kwargs: object) -> None:
            pass

        def start(self) -> None:
            pass

        def wait(self) -> None:
            pass

    monkeypatch.setattr(cli, "Service", FakeService)
    monkeypatch.setattr(cli.cli_shared, "serve_context_or_exit", load)
    args = ["serve", "--no-open", "--config", str(tmp_path / "config")]
    if via_env:
        monkeypatch.setenv("LITGLEANER_BUNDLE", str(bundle))
    else:
        args.extend(["--bundle", str(bundle)])
    result = CliRunner().invoke(cli.app, args)
    assert result.exit_code == 0, result.exception
    assert received == [bundle]
    assert result.stdout.splitlines()[-1] == FakeService.launch_url


def test_settings_hot_reload_keeps_bundle_prompts(tmp_path: Path):
    bundle = _tracked_bundle(tmp_path)
    loaded, context = serve_context_or_exit(tmp_path / "appdata/config", bundle_dir=bundle)
    runtime = ModelRuntime(loaded, context, MemorySecrets())
    before = {path.name: path.read_bytes() for path in (bundle / "config").glob("*.yaml")}
    draft = ModelDraft("new", "openai_chat", "model", ("ask",), None, None)
    try:
        runtime.save_sources({"crossref": False})
        runtime.save(draft)
        route = runtime.snapshot().llm.routes["ask"]
        assert route.prompt.text == (bundle / "prompts/ask.md").read_text(encoding="utf-8")
        assert before == {
            path.name: path.read_bytes() for path in (bundle / "config").glob("*.yaml")
        }
        assert not (loaded.settings_dir / "llm.yaml").exists()
        assert not (loaded.settings_dir / "sources.yaml").exists()
        assert (loaded.settings_dir / "llm.local.yaml").is_file()
        assert (loaded.settings_dir / "sources.local.yaml").is_file()
        model_diff = yaml.safe_load((loaded.settings_dir / "llm.local.yaml").read_bytes())
        source_diff = yaml.safe_load((loaded.settings_dir / "sources.local.yaml").read_bytes())
        assert set(model_diff) == {"providers", "tasks"}
        assert set(model_diff["providers"]) == {"new"}
        assert set(model_diff["tasks"]) == {"ask"}
        assert set(source_diff) == {"sources"}
        assert set(source_diff["sources"]) == {"crossref"}
    finally:
        context.store.dispose()


def test_stdin_eof_requests_graceful_stop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    bundle = _tracked_bundle(tmp_path)
    loaded, context = serve_context_or_exit(tmp_path / "appdata/config", bundle_dir=bundle)
    service = Service(loaded, context, secrets=MemorySecrets())
    stopped = threading.Event()
    monkeypatch.setattr(service, "stop", stopped.set)
    try:
        watcher = watch_stdin(service, io.StringIO("ignored\ninput\n"))
        assert watcher.daemon
        watcher.join(2)
        assert not watcher.is_alive()
        service.wait()
        assert stopped.is_set()
    finally:
        context.store.dispose()


@pytest.mark.parametrize("enabled", [False, True])
def test_cli_stdin_flag_starts_watcher(monkeypatch: pytest.MonkeyPatch, enabled: bool):
    watched: list[object] = []

    class FakeService:
        launch_url = "http://127.0.0.1:43123/launch?token=test"

        def __init__(self, *args: object, **kwargs: object):
            pass

        def start(self):
            pass

        def wait(self):
            pass

    monkeypatch.setattr(cli, "Service", FakeService)
    monkeypatch.setattr(cli, "watch_stdin", watched.append)
    monkeypatch.setattr(cli.cli_shared, "serve_context_or_exit", lambda *args, **kw: (None, None))
    args = ["serve", "--no-open"]
    if enabled:
        args.append("--exit-on-stdin-close")
    result = CliRunner().invoke(cli.app, args)
    assert result.exit_code == 0, result.exception
    assert len(watched) == int(enabled)
