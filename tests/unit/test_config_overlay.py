from pathlib import Path

import pytest
import yaml

from litgleaner.domain.errors import ConfigError
from litgleaner.infra.config_overlay import LocalOverlay, merge_layers, overlay_diff

BASE = {
    "budget": {"daily_usd": 2.0, "daily_tokens_unpriced": 100},
    "providers": {"a": {"adapter": "x", "options": {"k": 1, "j": 2}}},
    "tasks": {"ask": {"provider": "a", "model": "m"}},
    "favorite_models": ["a"],
}


def test_merge_replaces_second_level_entries_whole():
    local = {
        "budget": {"daily_usd": 5.0},
        "providers": {"a": {"adapter": "x", "options": {"k": 9}}, "b": {"adapter": "y"}},
        "favorite_models": ["z"],
    }
    merged = merge_layers(BASE, local)
    assert merged["budget"] == {"daily_usd": 5.0, "daily_tokens_unpriced": 100}
    assert merged["providers"]["a"]["options"] == {"k": 9}
    assert set(merged["providers"]) == {"a", "b"}
    assert merged["tasks"] == BASE["tasks"]
    assert merged["favorite_models"] == ["z"]


def test_merge_does_not_mutate_inputs():
    local = {"budget": {"daily_usd": 5.0}}
    merge_layers(BASE, local)
    assert BASE["budget"]["daily_usd"] == 2.0


def test_diff_keeps_only_changes_and_roundtrips():
    full = merge_layers(BASE, {"tasks": {"ask": {"provider": "b", "model": "n"}}})
    full["budget"] = {**full["budget"], "daily_usd": 3.0}
    diff = overlay_diff(BASE, full)
    assert diff == {"budget": {"daily_usd": 3.0}, "tasks": {"ask": {"provider": "b", "model": "n"}}}
    assert merge_layers(BASE, diff) == full


def test_diff_of_identical_is_empty():
    assert overlay_diff(BASE, merge_layers(BASE, {})) == {}


def test_load_without_local_file_returns_base(tmp_path: Path):
    (tmp_path / "llm.yaml").write_text(yaml.safe_dump(BASE))
    overlay = LocalOverlay(
        tmp_path / "llm.yaml", tmp_path / "llm.local.yaml", "t_read", "t_changed"
    )
    assert overlay.load() == BASE


def test_commit_writes_only_local_and_leaves_base_bytes(tmp_path: Path):
    base = tmp_path / "llm.yaml"
    base.write_text(yaml.safe_dump(BASE))
    before = base.read_bytes()
    overlay = LocalOverlay(base, tmp_path / "llm.local.yaml", "t_read", "t_changed")
    full = merge_layers(BASE, {"budget": {"daily_usd": 9.0}})
    overlay.write(full)
    assert base.read_bytes() == before
    assert yaml.safe_load(overlay.path.read_text()) == {"budget": {"daily_usd": 9.0}}
    overlay.write(merge_layers(BASE, {"budget": {"daily_usd": 8.0}}))
    assert yaml.safe_load(overlay.path.with_suffix(".yaml.bak").read_text()) == {
        "budget": {"daily_usd": 9.0}
    }


def test_commit_rejects_external_edit(tmp_path: Path):
    base = tmp_path / "llm.yaml"
    base.write_text(yaml.safe_dump(BASE))
    overlay = LocalOverlay(base, tmp_path / "llm.local.yaml", "t_read", "t_changed")
    overlay.write(merge_layers(BASE, {"budget": {"daily_usd": 9.0}}))
    overlay.path.write_text("budget: {daily_usd: 1.0}\n")
    with pytest.raises(Exception, match=r"^t_changed$"):
        overlay.write(BASE)


def test_non_mapping_local_file_is_config_error(tmp_path: Path):
    base = tmp_path / "llm.yaml"
    base.write_text(yaml.safe_dump(BASE))
    (tmp_path / "llm.local.yaml").write_text("- 1\n")
    with pytest.raises(ConfigError):
        LocalOverlay(base, tmp_path / "llm.local.yaml", "t_read", "t_changed").load()
