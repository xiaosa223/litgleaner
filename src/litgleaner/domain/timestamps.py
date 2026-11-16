from datetime import datetime


def timestamp(value: str) -> float:
    try:
        return datetime.fromisoformat(value).timestamp()
    except (ValueError, OverflowError, OSError):
        return float(value) if value.isdecimal() else 0.0
