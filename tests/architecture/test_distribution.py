from pathlib import Path
from subprocess import check_output

import yaml

ROOT = Path(__file__).parents[2]


def test_model_template_is_disabled_and_portable():
    text = (ROOT / "config/llm.yaml").read_text(encoding="utf-8")
    config = yaml.safe_load(text)
    assert all(provider["enabled"] is False for provider in config["providers"].values())
    assert all(address not in text.lower() for address in ("127.0.0.1", "localhost", "labs/"))
    assert "principle" in config["tasks"]


def test_only_demo_topic_is_tracked():
    tracked = check_output(["git", "ls-files", "--", "config/topics/"], cwd=ROOT, text=True)
    assert tracked.splitlines() == ["config/topics/demo-topic.yaml"]


def test_removed_email_inbox_has_no_adapter():
    assert not (ROOT / "src/litgleaner/adapters/email/inbox_drain.py").exists()


def test_documented_mcp_signatures_match_transport():
    text = (ROOT / "docs/ARCHITECTURE.md").read_text(encoding="utf-8")
    assert "`get_profile()`" in text
    assert "`comparison_table(paper_ids, topic_id?)`" in text
