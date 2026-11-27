import plistlib
import subprocess
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from litgleaner.domain.errors import ConfigError, InvalidRequest
from litgleaner.infra import autostart
from litgleaner.ports import source_settings


def test_autostart_view_and_embedding_defaults_match_public_contract():
    view = source_settings.AutostartSettingsView(True, False, "linux", "unavailable")
    assert view.enabled is True
    assert view.supported is False
    assert view.reason == "unavailable"
    embedding = source_settings.EmbeddingSettingsView(False, None, None, False, 0, 0, 0)
    assert embedding.runtime_installed is True


def test_autostart_dependencies_can_be_injected_without_host_changes(tmp_path: Path):
    settings = autostart.build_autostart(
        tmp_path / "config",
        None,
        home=tmp_path,
        platform="linux",
        env={
            "XDG_CONFIG_HOME": str(tmp_path / "xdg"),
            "LITGLEANER_AUTOSTART_COMMAND": '"/opt/Reader App/reader" --quiet',
        },
    )
    assert settings.view().platform == "linux"
    assert settings.save(True).enabled
    entry = tmp_path / "xdg" / "autostart" / "litgleaner.desktop"
    assert '"/opt/Reader App/reader" "--quiet"' in entry.read_text()
    assert not settings.save(False).enabled


def test_autostart_command_override_preserves_quoted_arguments(tmp_path: Path, monkeypatch):
    monkeypatch.setenv(
        "LITGLEANER_AUTOSTART_COMMAND", '"/opt/Reader App/reader" --profile "my profile"'
    )
    monkeypatch.setattr(autostart.sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    settings = autostart.build_autostart(tmp_path / "config", tmp_path / "bundle")
    assert settings.save(True).enabled
    entry = tmp_path / "Library" / "LaunchAgents" / "com.litgleaner.app.plist"
    assert plistlib.loads(entry.read_bytes())["ProgramArguments"] == [
        "/opt/Reader App/reader",
        "--profile",
        "my profile",
    ]


def test_packaged_macos_registration_opens_existing_app(tmp_path: Path, monkeypatch):
    app = tmp_path / "读论文 LitGleaner.app"
    executable = app / "Contents" / "MacOS" / "LitGleaner"
    executable.parent.mkdir(parents=True)
    executable.touch()
    bundle = app / "Contents" / "Resources" / "bundle"
    monkeypatch.setattr(autostart.sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    settings = autostart.build_autostart(tmp_path / "config", bundle)
    assert settings.view().platform == "darwin"
    assert settings.save(True).enabled
    (entry,) = (tmp_path / "Library" / "LaunchAgents").glob("*.plist")
    data = plistlib.loads(entry.read_bytes())
    assert data["RunAtLoad"] is True
    assert data["ProgramArguments"] == ["/usr/bin/open", "-gj", "-a", str(app)]
    assert settings.save(True).enabled
    assert not settings.save(False).enabled
    assert not entry.exists()
    assert not settings.save(False).enabled


@pytest.mark.parametrize("config_home", [None, "relative-xdg", "absolute-xdg"])
def test_linux_xdg_desktop_entry_registers_at_login(
    tmp_path: Path, monkeypatch, config_home: str | None
):
    config = tmp_path / ".config"
    if config_home is None:
        monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    elif config_home == "absolute-xdg":
        config = tmp_path / config_home
        monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    else:
        monkeypatch.setenv("XDG_CONFIG_HOME", config_home)
    monkeypatch.setattr(autostart.sys, "platform", "linux")
    monkeypatch.setattr(Path, "home", staticmethod(lambda: tmp_path))
    settings_dir = tmp_path / 'space % $ " ` quote'
    settings = autostart.build_autostart(settings_dir, None)
    assert settings.view().supported
    assert not settings.view().enabled
    assert settings.save(True).enabled
    entry = config / "autostart" / "litgleaner.desktop"
    entry_text = entry.read_text(encoding="utf-8")
    assert entry_text.startswith("[Desktop Entry]\nType=Application\nName=LitGleaner\n")
    assert 'Exec="/bin/sh" "-c"' in entry_text
    assert ">/dev/null" in entry_text
    assert '"--no-open" "--config"' in entry_text
    assert r'space %% \\$ \\" \\` quote"' in entry_text
    assert "\nTerminal=false\n" in entry_text
    assert autostart.build_autostart(settings_dir, None).view().enabled
    assert not settings.save(False).enabled
    assert not entry.exists()


@pytest.mark.parametrize(
    "override",
    [
        None,
        r"C:\Python\python.exe -m litgleaner.cli serve",
        r'"C:\Program Files\Python\python.exe" --config "C:\Reader Data\config"',
    ],
)
def test_windows_run_registration_preserves_executable_and_config_arguments(monkeypatch, override):
    value = None

    def query(_key, _name):
        assert _name == "LitGleaner"
        if value is None:
            raise FileNotFoundError
        return value

    def write(_key, _name, _reserved, kind, command):
        assert _name == "LitGleaner"
        nonlocal value
        value = (command, kind)

    def delete(_key, _name):
        assert _name == "LitGleaner"
        nonlocal value
        value = None

    registry = SimpleNamespace(
        HKEY_CURRENT_USER=1,
        REG_SZ=2,
        KEY_SET_VALUE=3,
        OpenKey=Mock(side_effect=lambda *_args: nullcontext("key")),
        CreateKey=Mock(return_value=nullcontext("key")),
        QueryValueEx=query,
        SetValueEx=write,
        DeleteValue=delete,
    )
    monkeypatch.setattr(autostart.sys, "executable", r"C:\Program Files\Python\python.exe")
    config = Path("reader configuration")
    env = {} if override is None else {"LITGLEANER_AUTOSTART_COMMAND": override}
    settings = autostart.build_autostart(config, None, platform="win32", registry=registry, env=env)
    assert not settings.view().enabled
    assert settings.save(True).enabled
    command = subprocess.list2cmdline(
        (
            autostart.sys.executable,
            "-m",
            "litgleaner.cli",
            "serve",
            "--no-open",
            "--config",
            str(config),
        )
    )
    assert value == (command if override is None else override, registry.REG_SZ)
    registry.CreateKey.assert_called_once_with(
        registry.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Run"
    )
    assert not settings.save(False).enabled
    assert value is None


@pytest.mark.parametrize("override", ["", " \t ", "C:\\Python\\python.exe\0 --quiet"])
def test_windows_override_rejects_blank_or_nul_without_registry_access(tmp_path: Path, override):
    registry = Mock()
    with pytest.raises(ConfigError, match="autostart_command_invalid"):
        autostart.build_autostart(
            tmp_path,
            None,
            platform="win32",
            registry=registry,
            env={"LITGLEANER_AUTOSTART_COMMAND": override},
        )
    assert registry.mock_calls == []


def test_unsupported_platform_and_registration_failures_are_reported(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(autostart.sys, "platform", "unsupported")
    settings = autostart.build_autostart(tmp_path, None)
    assert not settings.view().supported
    with pytest.raises(InvalidRequest, match="autostart_unsupported"):
        settings.save(True)

    state = autostart.LoginAutostart(
        Mock(side_effect=PermissionError("private path")),
        Mock(side_effect=PermissionError("private path")),
    )
    assert state.view().reason == "autostart_read_failed"
    with pytest.raises(ConfigError, match="autostart_save_failed"):
        state.save(True)
