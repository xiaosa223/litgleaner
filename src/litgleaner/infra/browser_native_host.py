"""Register the browser's local Native Messaging entry point."""

import base64
import hashlib
import json
import logging
import os
import shlex
import sys
from collections.abc import Sequence
from pathlib import Path

if sys.platform == "win32":
    import winreg

NATIVE_HOST_NAME = "org.litgleaner.browser_bridge"
EXTENSION_ID = "imgeininacpcolkkkaiobbonmkhfambd"
EXTENSION_PUBLIC_KEY = (
    "MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEAtOQu6o7dubTA7n06nqZ2URjiGFEmZLUU2"
    "/wSb7TlJXgKRtsEjtfqSx954YBpwv+xbxwZF+K7gfuCen3cvsEf6IOpqpjgKcjkdi4tv8S9YlWp"
    "PwmdecZDNRk4dblPAybr6XhIhJ6wZNO3GlhiTFjn1FwtSKpn2R3ZjvrnjgSD2Rr4onJM0t4KwkY"
    "kYLNn/FMFVNpTz3EGY7pIz2fa377VG+UIAWmv2kxNToLky8akdhzUD05/Kc4SjyqE63ZTxmEwKV"
    "zLkcQQr2R7ZeIAqJ9YGzZMNEGG6j6WYaahVqrZeJ3HAP7+dyTcMe1pZ6G98dhDdy1HGvA1bWct"
    "iWyUfmHE2wIDAQAB"
)
logger = logging.getLogger(__name__)


def derive_extension_id(public_key_b64: str) -> str:
    digest = hashlib.sha256(base64.b64decode(public_key_b64, validate=True)).hexdigest()
    return digest[:32].translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))


def _manifest_dirs(host_dir: Path) -> tuple[Path, ...]:
    if sys.platform == "win32":
        return (host_dir,)
    if sys.platform == "darwin":
        root = Path.home() / "Library" / "Application Support"
        names = ("Google/Chrome", "Microsoft Edge", "Chromium", "BraveSoftware/Brave-Browser")
    else:
        root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        names = ("google-chrome", "microsoft-edge", "chromium", "BraveSoftware/Brave-Browser")
    return tuple(root / name / "NativeMessagingHosts" for name in names)


def _windows_register(manifest: Path) -> None:
    if sys.platform == "win32":
        for browser in (
            "Google\\Chrome",
            "Microsoft\\Edge",
            "Chromium",
            "BraveSoftware\\Brave-Browser",
        ):
            key = f"Software\\{browser}\\NativeMessagingHosts\\{NATIVE_HOST_NAME}"
            try:
                with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as registry:
                    winreg.SetValueEx(registry, "", 0, winreg.REG_SZ, str(manifest))
            except OSError:
                logger.debug("Could not register browser host for %s", browser, exc_info=True)


def _write_wrapper(directory: Path, python: str, bridge_file: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    wrapper = directory / ("run-host.cmd" if sys.platform == "win32" else "run-host")
    args = [python, "-m", "litgleaner.browser_host", "--bridge-file", str(bridge_file.resolve())]
    if sys.platform == "win32":
        command = " ".join(f'"{arg.replace("%", "%%")}"' for arg in args)
        wrapper.write_text(f"@echo off\n{command}\n", encoding="utf-8")
    else:
        wrapper.write_text(f"#!/bin/sh\nexec {shlex.join(args)}\n", encoding="utf-8")
        wrapper.chmod(0o700)
    return wrapper


def ensure_native_host_registered(
    data_dir: Path,
    bridge_file: Path,
    *,
    python_executable: str | None = None,
    target_dirs: Sequence[Path] | None = None,
) -> None:
    assert derive_extension_id(EXTENSION_PUBLIC_KEY) == EXTENSION_ID
    if target_dirs is None and os.environ.get("PYTEST_CURRENT_TEST"):
        return
    try:
        host_dir = data_dir.resolve() / "browser-host"
        wrapper = _write_wrapper(host_dir, python_executable or sys.executable, bridge_file)
        directories = _manifest_dirs(host_dir) if target_dirs is None else target_dirs
    except OSError:
        logger.debug("Could not write native browser host", exc_info=True)
        return
    payload = {
        "name": NATIVE_HOST_NAME,
        "description": "LitGleaner browser bridge",
        "path": str(wrapper),
        "type": "stdio",
        "allowed_origins": [f"chrome-extension://{EXTENSION_ID}/"],
    }
    for directory in directories:
        try:
            directory.mkdir(parents=True, exist_ok=True)
            manifest = directory / f"{NATIVE_HOST_NAME}.json"
            manifest.write_text(json.dumps(payload), encoding="utf-8")
            if sys.platform == "win32" and target_dirs is None:
                _windows_register(manifest)
        except OSError:
            logger.debug("Could not register browser host in %s", directory, exc_info=True)
