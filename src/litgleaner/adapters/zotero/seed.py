from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from litgleaner.adapters.zotero.discovery import discover_data_dir
from litgleaner.adapters.zotero.library import LocalLibrary
from litgleaner.domain.errors import ConfigError
from litgleaner.ports.seed_library import SeedCollectionReader


class _AdapterSettings(Protocol):
    @property
    def adapter(self) -> str: ...

    @property
    def enabled(self) -> bool: ...

    @property
    def options(self) -> Mapping[str, Any]: ...


def build_seed_reader(
    sources: Mapping[str, _AdapterSettings],
    fulltext: Sequence[_AdapterSettings],
    library: _AdapterSettings | None,
) -> SeedCollectionReader | None:
    settings = (*sources.values(), *fulltext, library)
    paths = [
        Path(str(item.options["data_dir"]))
        for item in settings
        if item is not None
        and item.enabled
        and item.adapter.startswith("zotero")
        and item.options.get("mode", "local") == "local"
        and item.options.get("data_dir")
    ]
    try:
        return LocalLibrary(discover_data_dir(paths[0] if paths else None))
    except ConfigError:
        return None
