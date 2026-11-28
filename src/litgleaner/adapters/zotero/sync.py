import hashlib
from collections.abc import Mapping, Sequence
from typing import Any

from litgleaner.adapters.zotero.local_api import USER_PREFIX, LocalApi
from litgleaner.domain.errors import SchemaChanged
from litgleaner.domain.library import LibraryEntry, note_marker


def sync_note(
    api: LocalApi,
    parent: str,
    entry: LibraryEntry,
    children: Sequence[Mapping[str, Any]],
    token: str,
) -> None:
    digest = hashlib.sha256(entry.note_html.encode()).hexdigest()
    tag = f"litgleaner-note-sha256:{digest}"
    note = next(
        (
            child
            for child in children
            if child["data"].get("itemType") == "note"
            and note_marker(entry.key) in str(child["data"].get("note", ""))
        ),
        None,
    )
    if note is None:
        api.post_one(
            "/items",
            {
                "itemType": "note",
                "parentItem": parent,
                "note": entry.note_html,
                "tags": [{"tag": tag}],
            },
            token,
        )
        return
    tags = note["data"].get("tags", [])
    if any(item.get("tag") == tag for item in tags):
        return
    preserved = [
        item for item in tags if not str(item.get("tag", "")).startswith("litgleaner-note-sha256:")
    ]
    api.send(
        "PATCH",
        f"{USER_PREFIX}/items/{note['key']}",
        json={"note": entry.note_html, "tags": [*preserved, {"tag": tag}]},
        headers={
            "If-Unmodified-Since-Version": str(note.get("version", note["data"].get("version", 0)))
        },
    )


def read_identifiers(api: LocalApi) -> tuple[str, ...]:
    found: dict[str, str] = {}
    seen: set[str] = set()
    start = 0
    while True:
        items = api.objects(
            f"{USER_PREFIX}/items",
            {"tag": "已读", "format": "json", "start": str(start), "limit": "100"},
        )
        keys = {str(item["key"]) for item in items}
        if items and keys <= seen:
            raise SchemaChanged("文献列表分页没有前进")
        seen.update(keys)
        for item in items:
            data = item["data"]
            if data.get("itemType") not in {"note", "attachment", "annotation"}:
                found[str(item["key"])] = str(
                    data.get("DOI") or data.get("url") or data.get("title") or ""
                )
        if len(items) < 100:
            return tuple(found.values())
        start += len(items)
