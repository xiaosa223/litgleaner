"""ADR 0031 permits reading only the loopback port from Magpie settings."""

import json
import os
import sys
from pathlib import Path

import httpx

from litgleaner.ports.model_settings import LocalGatewayView

DEFAULT_PORT = 3425
_TIMEOUT = 0.75


def _settings_path() -> Path:
    if override := os.environ.get("LITGLEANER_MAGPIE_SETTINGS"):
        return Path(override).expanduser()
    home = Path.home()
    xdg = Path(os.environ.get("XDG_CONFIG_HOME") or home / ".config")
    standard = xdg / "magpie" / "settings.json"
    if standard.exists():
        return standard
    if sys.platform == "darwin":
        return home / "Library" / "Application Support" / "magpie" / standard.name
    if sys.platform == "win32":
        return (
            Path(os.environ.get("APPDATA") or home / "AppData" / "Roaming")
            / "magpie"
            / standard.name
        )
    return standard


def _port() -> int | None:
    try:
        with _settings_path().open(encoding="utf-8") as settings:
            data = json.load(settings)
    except FileNotFoundError:
        return DEFAULT_PORT
    except (OSError, ValueError, RuntimeError, RecursionError):
        return None
    port = data.get("port", DEFAULT_PORT) if isinstance(data, dict) else None
    return port if type(port) is int and 1 <= port <= 65535 else None


def detect_local_gateway(
    *, transport: httpx.BaseTransport | None = None
) -> LocalGatewayView | None:
    port = _port()
    if port is None:
        return None
    origin = f"http://127.0.0.1:{port}"
    try:
        with httpx.Client(timeout=_TIMEOUT, trust_env=False, transport=transport) as client:
            response = client.get(f"{origin}/api/hello")
            response.raise_for_status()
            result = response.json()
    except (httpx.HTTPError, ValueError, RecursionError):
        return None
    if not isinstance(result, dict) or result.get("name") != "magpie":
        return None
    return LocalGatewayView("Magpie", f"{origin}/v1", port, "magpie-litgleaner")
