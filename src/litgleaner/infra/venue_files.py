from pathlib import Path

import yaml

from litgleaner.domain.errors import ConfigError
from litgleaner.domain.venues import VenueEntry, VenueImportMode, merge_entries
from litgleaner.infra.atomic_file import read_optional, write_with_backup
from litgleaner.infra.journal_sets import JournalSet, load_journal_sets


def import_venue_file(
    directory: Path, incoming: tuple[VenueEntry, ...], mode: VenueImportMode
) -> dict[str, JournalSet]:
    journals = load_journal_sets(directory)
    path = directory / "venues.yaml"
    old = journals.get(path.stem, JournalSet())
    updated = JournalSet(issns=old.issns, entries=merge_entries(old.entries, incoming, mode))
    if updated != old:
        previous = read_optional(path, "无法读取期刊目录")
        content = yaml.safe_dump(
            updated.model_dump(mode="json"), allow_unicode=True, sort_keys=False
        )
        try:
            write_with_backup(path, content.encode(), previous)
        except OSError as error:
            raise ConfigError("无法保存期刊目录，请检查配置目录权限") from error
        journals[path.stem] = updated
    return journals
