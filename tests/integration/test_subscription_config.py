from pathlib import Path

import pytest
import yaml

from litgleaner.domain.errors import ConfigError
from litgleaner.infra.config import CHATGPT_PLAN_PROTOCOL, load_config


@pytest.fixture
def config(tmp_path):
    directory = tmp_path / "config"
    directory.mkdir()
    (directory / "app.yaml").write_text(
        yaml.safe_dump(
            {
                "database": "db",
                "blob_root": "blobs",
                "archive_dir": "archive",
                "prompts_dir": "prompts",
                "timezone": "UTC",
            }
        )
    )
    (directory / "sources.yaml").write_text("sources: {}\n")
    (directory / "channels.yaml").write_text("channels: {}\n")
    return directory


@pytest.mark.parametrize(
    "task",
    [
        "triage",
        "extract",
        "assess",
        "relate",
        "review",
        "ask",
        "translate",
        "guide",
        "evaluate",
        "draft",
        "profile",
        "map",
        "outline",
    ],
)
def test_layered_subscription_config_enforces_task_policy(config: Path, task):
    (config / "llm.yaml").write_text("providers: {personal: {adapter: openai_chat}}\n")
    (config / "llm.local.yaml").write_text(
        yaml.safe_dump(
            {
                "providers": {"personal": {"adapter": CHATGPT_PLAN_PROTOCOL}},
                "tasks": {task: {"provider": "personal", "model": "test-model", "prompt": task}},
            }
        )
    )
    if task in {"triage", "extract", "assess", "relate", "review"}:
        with pytest.raises(ConfigError, match="subscription_background_task_unsupported"):
            load_config(config)
    else:
        assert load_config(config).llm.tasks[task].provider == "personal"


@pytest.mark.parametrize("language", [{"ui": "ja"}, {"reading": "bad_lang"}])
def test_invalid_language_yaml_raises_config_error(config: Path, language):
    (config / "app.local.yaml").write_text(yaml.safe_dump({"language": language}))
    with pytest.raises(ConfigError, match="language"):
        load_config(config)
