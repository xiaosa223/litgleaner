import importlib
import os
import plistlib
import shlex
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from threading import Lock
from typing import Any

from litgleaner.domain.errors import ConfigError, InvalidRequest
from litgleaner.infra.atomic_file import atomic_write
from litgleaner.ports.source_settings import AutostartSettingsView

_ID = "com.litgleaner.app"
_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_UNSUPPORTED = "autostart_unsupported"


class LoginAutostart:
    def __init__(
        self,
        read: Callable[[], bool] | None = None,
        write: Callable[[bool], None] | None = None,
        *,
        platform: str | None = None,
    ) -> None:
        self._read = read
        self._write = write
        self._lock = Lock()
        self._platform = sys.platform if platform is None else platform

    def _view(self) -> AutostartSettingsView:
        if self._read is None:
            return AutostartSettingsView(False, False, self._platform)
        try:
            return AutostartSettingsView(self._read(), True, self._platform)
        except OSError:
            return AutostartSettingsView(False, False, self._platform, "autostart_read_failed")

    def view(self) -> AutostartSettingsView:
        with self._lock:
            return self._view()

    def save(self, enabled: bool) -> AutostartSettingsView:
        if self._write is None:
            raise InvalidRequest(_UNSUPPORTED)
        with self._lock:
            try:
                self._write(enabled)
            except OSError:
                raise ConfigError("autostart_save_failed") from None
            return self._view()


def _matches(path: Path, content: bytes) -> bool:
    try:
        return path.read_bytes() == content
    except FileNotFoundError:
        return False


def _file_registration(path: Path, content: bytes, platform: str) -> LoginAutostart:
    def write(enabled: bool) -> None:
        if enabled:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(path, content)
        else:
            path.unlink(missing_ok=True)

    return LoginAutostart(lambda: _matches(path, content), write, platform=platform)


def _macos(home: Path, command: tuple[str, ...]) -> LoginAutostart:
    path = home / "Library" / "LaunchAgents" / f"{_ID}.plist"
    content = plistlib.dumps({"Label": _ID, "ProgramArguments": command, "RunAtLoad": True})
    return _file_registration(path, content, "darwin")


def _desktop_arg(value: str) -> str:
    escaped = "".join(f"\\{char}" if char in '\\`$"' else char for char in value)
    escaped = escaped.replace("\\", "\\\\").replace("%", "%%")
    escaped = escaped.replace("\n", "\\n").replace("\r", "\\r").replace("\t", "\\t")
    return f'"{escaped}"'


def _linux(home: Path, command: tuple[str, ...], env: Mapping[str, str]) -> LoginAutostart:
    config = Path(env.get("XDG_CONFIG_HOME", ""))
    if not config.is_absolute():
        config = home / ".config"
    launch = ("/bin/sh", "-c", 'exec "$@" >/dev/null', "litgleaner-autostart", *command)
    arguments = " ".join(_desktop_arg(arg) for arg in launch)
    content = (
        f"[Desktop Entry]\nType=Application\nName=LitGleaner\nExec={arguments}\nTerminal=false\n"
    ).encode()
    return _file_registration(config / "autostart" / "litgleaner.desktop", content, "linux")


def _windows(line: str, platform: str, registry: Any = None) -> LoginAutostart:
    if platform == "win32":
        winreg = registry if registry is not None else importlib.import_module("winreg")
        if len(line.encode("utf-16-le")) // 2 > 260:
            return LoginAutostart(platform=platform)

        def read() -> bool:
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                    return bool(winreg.QueryValueEx(key, "LitGleaner") == (line, winreg.REG_SZ))
            except FileNotFoundError:
                return False

        def write(enabled: bool) -> None:
            if enabled:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _RUN_KEY) as key:
                    winreg.SetValueEx(key, "LitGleaner", 0, winreg.REG_SZ, line)
            else:
                try:
                    with winreg.OpenKey(
                        winreg.HKEY_CURRENT_USER, _RUN_KEY, 0, winreg.KEY_SET_VALUE
                    ) as key:
                        winreg.DeleteValue(key, "LitGleaner")
                except FileNotFoundError:
                    pass

        return LoginAutostart(read, write, platform=platform)
    return LoginAutostart(platform=platform)


def _command(
    settings_dir: Path, bundle_dir: Path | None, platform: str, env: Mapping[str, str]
) -> tuple[str, ...]:
    override = env.get("LITGLEANER_AUTOSTART_COMMAND")
    if override is not None:
        try:
            command = tuple(shlex.split(override))
        except ValueError:
            raise ConfigError("autostart_command_invalid") from None
        if not command or not command[0] or any("\0" in argument for argument in command):
            raise ConfigError("autostart_command_invalid")
        return command
    service = (
        sys.executable,
        "-m",
        "litgleaner.cli",
        "serve",
        "--no-open",
        "--config",
        str(settings_dir),
    )
    if bundle_dir is None:
        return service
    resources = bundle_dir.parent
    if platform == "darwin" and resources.name == "Resources":
        app = resources.parent.parent
        if app.suffix == ".app" and (resources.parent / "MacOS" / "LitGleaner").is_file():
            return ("/usr/bin/open", "-gj", "-a", str(app))
    if platform == "win32" and (app_exe := resources.parent / "LitGleaner.exe").is_file():
        return (str(app_exe),)
    return (*service, "--bundle", str(bundle_dir))


def build_autostart(
    settings_dir: Path,
    bundle_dir: Path | None,
    *,
    home: Path | None = None,
    platform: str | None = None,
    registry: Any = None,
    env: Mapping[str, str] | None = None,
) -> LoginAutostart:
    platform = sys.platform if platform is None else platform
    env = os.environ if env is None else env
    home = Path.home() if home is None else home
    override = env.get("LITGLEANER_AUTOSTART_COMMAND")
    if platform == "win32" and override is not None:
        if not override.strip() or "\0" in override:
            raise ConfigError("autostart_command_invalid")
        return _windows(override, platform, registry)
    command = _command(settings_dir, bundle_dir, platform, env)
    if platform == "darwin":
        return _macos(home, command)
    if platform == "linux":
        return _linux(home, command, env)
    return _windows(subprocess.list2cmdline(command), platform, registry)
