import html
from dataclasses import replace

from litgleaner.application.context import AppContext
from litgleaner.domain.library import LibraryEntry
from litgleaner.ports.library import ReferenceLibrary
from litgleaner.ports.library_sync import SyncReadStates


def current_library(ctx: AppContext) -> ReferenceLibrary | None:
    if ctx.local_settings is not None and ctx.local_settings.manages_library():
        return ctx.local_settings.current_library()
    return ctx.library


def with_current_library(ctx: AppContext) -> AppContext:
    resolved = current_library(ctx)
    return ctx if resolved is ctx.library else replace(ctx, library=resolved)


def enrich_entry(ctx: AppContext, entry: LibraryEntry) -> LibraryEntry:
    annotations = ctx.store.reader.annotations(entry.key)
    parts = [entry.note_html]
    for note in annotations:
        if note.quote:
            parts.append(f"<blockquote>{html.escape(note.quote)}</blockquote>")
        if note.body:
            parts.append(f"<p>{html.escape(note.body)}</p>")
    translated = ctx.store.library_sync.translated_pdf_key(entry.key)
    content = ctx.blobs.get(translated) if translated and ctx.blobs.exists(translated) else None
    return replace(
        entry,
        note_html="\n".join(parts),
        translated_pdf=content,
        translated_pdf_filename=translated.rsplit("/", 1)[-1] if translated else None,
    )


def sync_read_states(ctx: AppContext) -> int:
    library = current_library(ctx)
    if not isinstance(library, SyncReadStates):
        return 0
    count = 0
    for identifier in library.read_identifiers():
        if not identifier.strip():
            continue
        found = ctx.store.audit.resolve(identifier)
        if len(found) != 1:
            continue
        state = ctx.store.reader.get_state(found[0])
        if state is not None and state.status in {"abandoned", "read"}:
            continue
        position = dict(state.position) if state and state.position is not None else None
        ctx.store.reader.set_state(found[0], "read", position, ctx.now_iso())
        count += 1
    return count
