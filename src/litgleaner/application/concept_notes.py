from collections.abc import Iterable
from dataclasses import replace

from litgleaner.application import concept_links
from litgleaner.application.context import AppContext
from litgleaner.domain.concept_note import MAX_NOTE_LENGTH, ConceptNoteView
from litgleaner.domain.errors import InvalidRequest, NotFound


def latest(ctx: AppContext, roots: Iterable[str]) -> dict[str, ConceptNoteView]:
    groups = concept_links.groups(ctx, roots)
    notes = ctx.store.learning.concept_notes(
        member for group in groups.values() for member in group
    )
    result = {}
    for root, group in groups.items():
        note = max(
            (notes[member] for member in group if member in notes),
            key=lambda item: (item.updated_at or "", item.concept_id == root, item.concept_id),
            default=None,
        )
        if note is not None:
            result[root] = replace(note, concept_id=root)
    return result


def _require(ctx: AppContext, concept_id: str) -> str:
    root = concept_links.canonical(ctx).get(concept_id, concept_id)
    if ctx.store.knowledge.get(root) is None:
        raise NotFound("概念不存在")
    return root


def get(ctx: AppContext, concept_id: str) -> ConceptNoteView:
    root = _require(ctx, concept_id)
    return latest(ctx, (root,)).get(root) or ConceptNoteView(root, "", 0, None)


def save(ctx: AppContext, concept_id: str, body: str) -> ConceptNoteView:
    if len(body) > MAX_NOTE_LENGTH:
        raise InvalidRequest("概念笔记不能超过 4000 字")
    with ctx.store.atomic():
        root = _require(ctx, concept_id)
        return ctx.store.learning.add_concept_note(root, body, ctx.now_iso())
