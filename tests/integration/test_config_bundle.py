import re
import shutil
from pathlib import Path

import pytest
import yaml

from litgleaner.bootstrap import build_context
from litgleaner.domain.errors import ConfigError
from litgleaner.infra import config_seed
from litgleaner.infra.config import load_config
from litgleaner.infra.config_seed import seed_config

ROOT = Path(__file__).parents[2]


def _bundle(tmp_path: Path) -> Path:
    bundle = tmp_path / "bundle"
    shutil.copytree(ROOT / "tests/fixtures/demo_config", bundle / "config")
    shutil.copytree(ROOT / "prompts", bundle / "prompts")
    return bundle


def test_seed_copies_config_into_empty_target(tmp_path: Path):
    bundle = _bundle(tmp_path)
    target = tmp_path / "appdata" / "config"
    target.mkdir(parents=True)

    seed_config(bundle, target)

    assert (target / "app.yaml").read_bytes() == (bundle / "config/app.yaml").read_bytes()
    assert (target / "topics/demo-topic.yaml").is_file()
    assert not (target / "llm.yaml").exists()
    assert not (target / "sources.yaml").exists()


def test_seed_leaves_existing_config_untouched(tmp_path: Path):
    bundle = _bundle(tmp_path)
    target = tmp_path / "config"
    target.mkdir()
    original = "database: data/custom.db\n"
    (target / "app.yaml").write_text(original, encoding="utf-8")

    seed_config(bundle, target)

    assert (target / "app.yaml").read_text(encoding="utf-8") == original


def test_seed_rejects_nonempty_target_without_app(tmp_path: Path):
    bundle = _bundle(tmp_path)
    target = tmp_path / "config"
    target.mkdir()
    (target / "keep.txt").write_text("keep", encoding="utf-8")

    with pytest.raises(ConfigError, match=r"config.*清空|移除"):
        seed_config(bundle, target)


def test_seed_requires_bundle_app_template(tmp_path: Path):
    bundle = _bundle(tmp_path)
    (bundle / "config/app.yaml").unlink()

    with pytest.raises(ConfigError, match=re.escape(str(bundle))):
        seed_config(bundle, tmp_path / "config")


def test_prompts_use_bundle_when_config_is_seeded(tmp_path: Path):
    bundle = _bundle(tmp_path)
    config_dir = tmp_path / "config"
    seed_config(bundle, config_dir)
    config = load_config(config_dir, bundle_dir=bundle)

    assert config.prompts_path == bundle / "prompts"
    context = build_context(config, allow_missing_llm_keys=True)
    assert context.llm.routes
    assert all(route.prompt.text for route in context.llm.routes.values())


def test_prompts_use_config_root_without_bundle(tmp_path: Path):
    config_dir = tmp_path / "config"
    shutil.copytree(ROOT / "tests/fixtures/demo_config", config_dir)
    shutil.copytree(ROOT / "prompts", tmp_path / "prompts")

    config = load_config(config_dir)

    assert config.prompts_path == tmp_path / "prompts"


def test_reload_preserves_bundle_directory(tmp_path: Path):
    bundle = _bundle(tmp_path)
    config_dir = tmp_path / "config"
    seed_config(bundle, config_dir)
    loaded = load_config(config_dir, bundle_dir=bundle)

    reloaded = load_config(loaded.config_dir or config_dir, bundle_dir=loaded.bundle_dir)

    assert reloaded.bundle_dir == bundle


def test_seed_copy_failure_leaves_target_absent_and_removes_temporary_sibling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    bundle = _bundle(tmp_path)
    target = tmp_path / "appdata/config"

    def failed_copy(source: Path, temporary: Path, **kwargs: object):
        assert not target.exists()
        assert temporary.parent == target.parent
        temporary.mkdir()
        (temporary / "partial").write_text("partial", encoding="utf-8")
        raise OSError("copy failed")

    monkeypatch.setattr(config_seed.shutil, "copytree", failed_copy)
    with pytest.raises(ConfigError, match="复制默认配置失败"):
        seed_config(bundle, target)

    assert not target.exists()
    assert list(target.parent.iterdir()) == []


def test_bundle_bases_and_local_overlays(tmp_path: Path):
    bundle = _bundle(tmp_path)
    target = tmp_path / "config"
    seed_config(bundle, target)
    (target / "llm.local.yaml").write_text("budget:\n  daily_usd: 17\n", encoding="utf-8")
    (target / "sources.local.yaml").write_text(
        "sources:\n  extra:\n    adapter: fake\n", encoding="utf-8"
    )
    loaded = load_config(target, bundle_dir=bundle)
    assert loaded.base_dir == bundle / "config"
    assert loaded.llm.budget.daily_usd == 17
    assert "extra" in loaded.sources
    assert set(yaml.safe_load((bundle / "config/sources.yaml").read_bytes())["sources"]) <= set(
        loaded.sources
    )


@pytest.mark.parametrize("names", [("llm.yaml",), ("sources.yaml",), ("llm.yaml", "sources.yaml")])
def test_bundle_rejects_stale_base_copies(tmp_path: Path, names: tuple[str, ...]):
    bundle = _bundle(tmp_path)
    target = tmp_path / "config"
    seed_config(bundle, target)
    for name in names:
        shutil.copy2(bundle / "config" / name, target / name)
    with pytest.raises(ConfigError, match="删除") as raised:
        load_config(target, bundle_dir=bundle)
    assert all(name in str(raised.value) for name in names)
    assert "*.local.yaml" in str(raised.value)


def test_non_bundle_keeps_settings_base_and_bytes(tmp_path: Path):
    target = tmp_path / "config"
    shutil.copytree(ROOT / "tests/fixtures/demo_config", target)
    before = {path.name: path.read_bytes() for path in target.glob("*.yaml")}
    loaded = load_config(target)
    assert loaded.base_dir == loaded.settings_dir == target
    assert before == {path.name: path.read_bytes() for path in target.glob("*.yaml")}


def test_bundle_updates_supply_new_defaults_without_losing_overrides(tmp_path: Path):
    bundle = _bundle(tmp_path)
    target = tmp_path / "config"
    seed_config(bundle, target)
    local = "local_agents:\n  selected: codex\n"
    (target / "llm.local.yaml").write_text(local, encoding="utf-8")
    load_config(target, bundle_dir=bundle)
    model_path = bundle / "config/llm.yaml"
    model = yaml.safe_load(model_path.read_bytes())
    model["budget"]["daily_usd"] = 23
    model_path.write_text(yaml.safe_dump(model), encoding="utf-8")
    source_path = bundle / "config/sources.yaml"
    sources = yaml.safe_load(source_path.read_bytes())
    sources["sources"]["added"] = {"adapter": "fake_source"}
    source_path.write_text(yaml.safe_dump(sources), encoding="utf-8")
    loaded = load_config(target, bundle_dir=bundle)
    assert loaded.llm.budget.daily_usd == 23
    assert loaded.llm.local_agents.selected == "codex"
    assert "added" in loaded.sources
    assert (target / "llm.local.yaml").read_text(encoding="utf-8") == local
