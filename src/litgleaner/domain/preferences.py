import json
import re
from collections.abc import Mapping

from litgleaner.domain.errors import InvalidRequest

type JSONValue = bool | int | float | str | list[JSONValue] | dict[str, JSONValue] | None

_KEY = re.compile(r"[a-z0-9][a-z0-9:._-]{0,119}")


def validate_preference_key(key: str) -> None:
    if _KEY.fullmatch(key) is None:
        raise InvalidRequest(
            "偏好键须以小写字母或数字开头，仅含小写字母、数字和 :._-，最长 120 字符"
        )


def serialize_preference_value(value: JSONValue) -> str:
    try:
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        size = len(encoded.encode("utf-8"))
    except (ValueError, TypeError, UnicodeError, RecursionError) as error:
        raise InvalidRequest("偏好值必须是有效 JSON") from error
    if size > 16384:
        raise InvalidRequest("偏好值序列化后不能超过 16384 字节")
    return encoded


def validate_preference(key: str, value: JSONValue, existing: Mapping[str, JSONValue]) -> None:
    validate_preference_key(key)
    serialize_preference_value(value)
    if key not in existing and len(existing) >= 500:
        raise InvalidRequest("偏好最多保存 500 个键，请先删除不再使用的偏好")
