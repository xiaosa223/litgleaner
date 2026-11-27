import pytest
import yaml
from tests.integration.test_topic_files import TOPIC

from litgleaner.domain.errors import ConfigError, InvalidRequest
from litgleaner.domain.topic import Topic
from litgleaner.infra.config_files import load_config_file
from litgleaner.infra.topic_files import TopicFiles


def test_collection_alias_round_trips_and_disk_guard_remains(tmp_path):
    path = tmp_path / "eeg.yaml"
    data = TOPIC.model_dump(mode="json")
    data["seeds"]["zotero_collection"] = "Research/Seeds"
    path.write_text("# Notes\n" + yaml.safe_dump(data))
    loaded = load_config_file(path, Topic)
    assert loaded.seeds.collection == "Research/Seeds"
    files = TopicFiles(tmp_path)
    assert files.load_all(["default"], [])[0]["eeg"] == loaded
    after = loaded.model_copy(update={"name": "Updated"})
    files.update(loaded, after)
    assert "# Notes" in path.read_text()
    path.write_text(path.read_text().replace("Updated", "External"))
    with pytest.raises(InvalidRequest, match="topic_changed_on_disk"):
        files.update(after, loaded)


def test_conflicting_collection_alias_is_rejected(tmp_path):
    path = tmp_path / "eeg.yaml"
    data = TOPIC.model_dump(mode="json")
    data["seeds"].update(collection="One", zotero_collection="Two")
    path.write_text(yaml.safe_dump(data))
    with pytest.raises(ConfigError, match="冲突"):
        load_config_file(path, Topic)
    assert TopicFiles(tmp_path).load_all(["default"], [])[0] == {}
