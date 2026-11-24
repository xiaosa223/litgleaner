"""config/journals/ 下的期刊清单与合并后的期刊目录。"""

from collections.abc import Mapping
from pathlib import Path

from litgleaner.domain.base import FrozenModel
from litgleaner.domain.venues import VenueCatalog, VenueEntry, merge_entries
from litgleaner.infra.config_files import load_config_file


class JournalSet(FrozenModel):
    issns: tuple[str, ...] = ()
    entries: tuple[VenueEntry, ...] = ()


def load_journal_sets(directory: Path) -> dict[str, JournalSet]:
    paths = sorted(directory.glob("*.yaml"), key=lambda path: (path.stem == "venues", path.name))
    return {path.stem: load_config_file(path, JournalSet) for path in paths}


def build_venue_catalog(journals: Mapping[str, JournalSet]) -> VenueCatalog:
    entries: tuple[VenueEntry, ...] = ()
    for journal in journals.values():
        entries = merge_entries(entries, journal.entries, "merge")
    return VenueCatalog(entries=entries)
