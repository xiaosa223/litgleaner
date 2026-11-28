from pathlib import Path

import pytest

from litgleaner.domain.errors import InvalidRequest
from litgleaner.infra import data_dir_settings


@pytest.mark.parametrize("platform", ["darwin", "win32", "linux"])
def test_os_data_root_and_override(tmp_path, monkeypatch, platform):
    monkeypatch.delenv("LITGLEANER_APP_DATA_DIR", raising=False)
    monkeypatch.delenv("APPDATA", raising=False)
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.setattr(data_dir_settings.sys, "platform", platform)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    expected = {
        "darwin": "Library/Application Support",
        "win32": "AppData/Roaming",
        "linux": ".local/share",
    }
    assert data_dir_settings.app_data_root() == tmp_path / expected[platform]
    monkeypatch.setenv("LITGLEANER_APP_DATA_DIR", str(tmp_path / "override"))
    assert data_dir_settings.app_data_root() == tmp_path / "override"


@pytest.mark.parametrize(
    "content", ["broken-json", "[]", '{"data_dir": 12}', '{"data_dir": "relative/path"}']
)
def test_invalid_pointer_is_not_silently_accepted(tmp_path, monkeypatch, content):
    monkeypatch.setenv("LITGLEANER_APP_DATA_DIR", str(tmp_path))
    pointer = data_dir_settings.pointer_path()
    pointer.parent.mkdir(parents=True)
    pointer.write_text(content)
    with pytest.raises(InvalidRequest):
        data_dir_settings.resolve_configured_data_dir()
