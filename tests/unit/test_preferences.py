import pytest

from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.preferences import validate_preference


@pytest.mark.parametrize("key", ["", "A", "_a", ":a", "a/b", "a\n", "中", "a" * 121])
def test_invalid_keys(key):
    with pytest.raises(InvalidRequest):
        validate_preference(key, None, {})


@pytest.mark.parametrize("key", ["0", "a", "a:._-09", "a" * 120])
def test_valid_keys(key):
    validate_preference(key, {"nested": [None, True, 3, 1.5, "中文"]}, {})


def test_value_limit_counts_serialized_utf8_bytes():
    validate_preference("key", "x" * 16382, {})
    validate_preference("key", "中" * 5460 + "xx", {})
    for value in ("x" * 16383, "中" * 5461, "\n" * 8192):
        with pytest.raises(InvalidRequest):
            validate_preference("key", value, {})


def test_capacity_allows_replacement_only():
    existing = {f"key{index}": None for index in range(500)}
    validate_preference("key0", False, existing)
    with pytest.raises(InvalidRequest):
        validate_preference("new", None, existing)


@pytest.mark.parametrize("value", [float("nan"), float("inf"), "\ud800"])
def test_non_json_values_are_invalid_requests(value):
    with pytest.raises(InvalidRequest):
        validate_preference("key", value, {})
