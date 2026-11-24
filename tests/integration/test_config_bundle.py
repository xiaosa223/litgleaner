import shutil
from pathlib import Path

import pytest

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

    with pytest.raises(ConfigError, match=str(bundle)):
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

    def failed_copy(source: Path, temporary: Path):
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
