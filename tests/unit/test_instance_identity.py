import pytest

from litgleaner.domain.errors import ConfigError
from litgleaner.infra.instance_identity import load_instance_id


def test_identity_is_created_once_per_data_directory(tmp_path):
    first = load_instance_id(tmp_path / "data")
    assert len(first) >= 32
    assert load_instance_id(tmp_path / "data") == first
    assert load_instance_id(tmp_path / "other") != first


def test_corrupted_identity_is_reported_instead_of_silently_replaced(tmp_path):
    (tmp_path / "instance-id").write_text("not valid!", encoding="utf-8")
    with pytest.raises(ConfigError, match="instance-id"):
        load_instance_id(tmp_path)
