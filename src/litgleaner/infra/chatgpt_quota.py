from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from sqlite3 import Error, connect

from litgleaner.domain.errors import BudgetExceeded, ConfigError


class ChatGPTQuota:
    def __init__(self, directory: Path, provider: str) -> None:
        self._path = directory / "subscription-quota.sqlite3"
        self._provider = provider

    def reserve(self, limit: int) -> None:
        if limit == 0:
            raise BudgetExceeded("subscription_daily_call_limit")
        day = datetime.now(UTC).date().isoformat()
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with closing(connect(self._path)) as db, db:
                db.execute(
                    "CREATE TABLE IF NOT EXISTS quota (provider TEXT, day TEXT, calls INTEGER, "
                    "PRIMARY KEY (provider, day))"
                )
                result = db.execute(
                    "INSERT INTO quota VALUES (?, ?, 1) ON CONFLICT (provider, day) "
                    "DO UPDATE SET calls = calls + 1 WHERE calls < ?",
                    (self._provider, day, limit),
                )
                if result.rowcount != 1:
                    raise BudgetExceeded("subscription_daily_call_limit")
        except (Error, OSError, OverflowError):
            raise ConfigError("subscription_quota_unavailable") from None
