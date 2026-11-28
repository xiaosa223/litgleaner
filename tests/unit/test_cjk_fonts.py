import os
from pathlib import Path

import pytest

from litgleaner.infra import cjk_fonts
from litgleaner.infra.cjk_fonts import system_font_paths


@pytest.fixture(autouse=True)
def isolate_fonts(monkeypatch):
    monkeypatch.delenv("LITGLEANER_CJK_FONT", raising=False)
    monkeypatch.setattr(cjk_fonts, "system_font_paths", lambda: ())


@pytest.mark.parametrize(
    ("suffix", "media_type"),
    [(".ttf", "font/ttf"), (".otf", "font/otf"), (".ttc", "font/collection")],
)
def test_environment_font_is_read_without_modification(tmp_path, monkeypatch, suffix, media_type):
    font = tmp_path / f"中文{suffix}"
    font.write_bytes(b"font data")
    monkeypatch.setenv("LITGLEANER_CJK_FONT", str(font))
    before = font.stat()
    assert cjk_fonts.load_cjk_font() == (b"font data", media_type)
    assert font.stat().st_mtime_ns == before.st_mtime_ns
    assert font.read_bytes() == b"font data"


@pytest.mark.parametrize("kind", ["missing", "directory", "symlink", "unreadable", "unknown"])
def test_invalid_environment_font_is_not_served(tmp_path, monkeypatch, kind):
    font = tmp_path / "font.ttf"
    if kind == "directory":
        font.mkdir()
    elif kind == "symlink":
        target = tmp_path / "target.ttf"
        target.write_bytes(b"secret")
        font.symlink_to(target)
    elif kind == "unreadable":
        if os.name == "nt":
            pytest.skip("Windows chmod does not clear owner read bit")
        font.write_bytes(b"secret")
        font.chmod(0)
    elif kind == "unknown":
        font = tmp_path / "secret.txt"
        font.write_bytes(b"secret")
    monkeypatch.setenv("LITGLEANER_CJK_FONT", str(font))
    assert cjk_fonts.load_cjk_font() is None


def test_missing_override_falls_back_to_system_font(tmp_path, monkeypatch):
    font = tmp_path / "system.ttc"
    font.write_bytes(b"system font")
    monkeypatch.setenv("LITGLEANER_CJK_FONT", str(tmp_path / "missing.ttf"))
    monkeypatch.setattr(cjk_fonts, "system_font_paths", lambda: (font,))
    assert cjk_fonts.load_cjk_font() == (b"system font", "font/collection")


def test_environment_font_has_priority_over_system_font(tmp_path, monkeypatch):
    override = tmp_path / "override.ttf"
    override.write_bytes(b"override")
    system = tmp_path / "system.ttf"
    system.write_bytes(b"system")
    monkeypatch.setenv("LITGLEANER_CJK_FONT", str(override))
    monkeypatch.setattr(cjk_fonts, "system_font_paths", lambda: (system,))
    assert cjk_fonts.load_cjk_font() == (b"override", "font/ttf")


def test_file_replaced_during_probe_is_not_served(tmp_path, monkeypatch):
    font = tmp_path / "font.ttf"
    font.write_bytes(b"original")
    replacement = tmp_path / "replacement.ttf"
    replacement.write_bytes(b"replacement")
    monkeypatch.setenv("LITGLEANER_CJK_FONT", str(font))
    real_open = cjk_fonts.os.open

    def replace_then_open(path, flags):
        replacement.replace(font)
        return real_open(path, flags)

    monkeypatch.setattr(cjk_fonts.os, "open", replace_then_open)
    assert cjk_fonts.load_cjk_font() is None


@pytest.mark.parametrize("system", ["Darwin", "Windows", "Linux"])
def test_platform_candidates_are_standard_font_files(monkeypatch, system):
    monkeypatch.setattr(cjk_fonts.platform, "system", lambda: system)
    paths = system_font_paths()
    assert paths
    assert all(isinstance(path, Path) for path in paths)
    assert all(path.suffix.lower() in {".ttf", ".otf", ".ttc"} for path in paths)
    expected = {"Darwin": "PingFang", "Windows": "msyh", "Linux": "NotoSansCJK"}
    assert any(expected[system] in str(path) for path in paths)


def test_darwin_candidates_include_arial_unicode(monkeypatch):
    monkeypatch.setattr(cjk_fonts.platform, "system", lambda: "Darwin")
    assert Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf") in system_font_paths()
