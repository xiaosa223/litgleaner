from pathlib import Path

import pytest
import yaml

from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.rubric_presets import RUBRIC_PRESETS
from litgleaner.domain.topic import Topic
from litgleaner.domain.venues import parse_venue_csv
from litgleaner.infra.journal_sets import build_venue_catalog, load_journal_sets
from litgleaner.infra.rubric_files import save_rubric_files
from litgleaner.infra.topic_files import TopicFiles
from litgleaner.infra.venue_files import import_venue_file


def test_venues_replace_preserves_other_journal_files_and_the_legacy_issns(tmp_path: Path):
    journals = tmp_path / "journals"
    journals.mkdir()
    old = journals / "base.yaml"
    old.write_text(yaml.safe_dump({"issns": ["0162-8828"], "entries": [{"name": "Curated"}]}))
    managed = journals / "venues.yaml"
    managed.write_text(yaml.safe_dump({"issns": ["2041-1723"], "entries": [{"name": "Old"}]}))
    imported = import_venue_file(journals, parse_venue_csv("name,if\nNew,10"), "replace")
    assert imported == load_journal_sets(journals)
    assert [entry.name for entry in build_venue_catalog(imported).entries] == ["Curated", "New"]
    assert imported["venues"].issns == ("2041-1723",)
    assert yaml.safe_load(managed.with_suffix(".yaml.bak").read_text())["entries"] == [
        {"name": "Old"}
    ]


def test_rubric_fork_rolls_back_if_topic_changed_on_disk(tmp_path: Path):
    topic = Topic.model_validate(
        {
            "id": "a",
            "name": "A",
            "background": "B",
            "content": "C",
            "goals": [{"id": "g", "text": "G"}],
            "rubric": "default",
            "query": {"include": ["A"]},
        }
    )
    topics = TopicFiles(tmp_path / "topics")
    topics.create(topic.model_copy(update={"name": "Edited"}))
    fork = RUBRIC_PRESETS[0].rubric.model_copy(update={"id": topic.id})
    with pytest.raises(InvalidRequest, match="topic_changed_on_disk"):
        save_rubric_files(tmp_path, topic, topic.model_copy(update={"rubric": fork.id}), fork, None)
    assert not (tmp_path / "rubrics/a.json").exists()
    assert yaml.safe_load((tmp_path / "topics/a.yaml").read_text())["rubric"] == "default"
