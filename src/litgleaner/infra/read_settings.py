from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from litgleaner.domain.errors import ConfigError
from litgleaner.domain.retention import RetentionPolicy

if TYPE_CHECKING:
    from collections.abc import Callable, Mapping

    from litgleaner.domain.rubric import Rubric
    from litgleaner.domain.topic import Topic
    from litgleaner.domain.venues import VenueCatalog
    from litgleaner.infra.config import AppSettings


@dataclass(frozen=True)
class ReadSettings:
    config_dir: Path
    app: "AppSettings"
    topics: "Mapping[str, Topic]"
    rubrics: "Mapping[str, Rubric]"
    venue_catalog: "VenueCatalog"
    timezone: ZoneInfo
    journal_sets: "Mapping[str, tuple[str, ...]]"
    _load_retention: "Callable[[], RetentionPolicy]"

    @property
    def root(self) -> Path:
        return self.config_dir.parent

    def path(self, relative: str) -> Path:
        return self.root / relative

    @property
    def database_path(self) -> Path:
        return self.path(self.app.database)

    @property
    def database_url(self) -> str:
        return f"sqlite:///{self.database_path}"

    @property
    def retention(self) -> RetentionPolicy:
        return self._load_retention()


def load_timezone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ConfigError(f"无效的时区：{name}") from error
