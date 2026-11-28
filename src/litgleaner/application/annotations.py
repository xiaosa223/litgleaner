from litgleaner.application import paper_mentions
from litgleaner.application.context import AppContext
from litgleaner.domain.errors import NotFound
from litgleaner.domain.paper_mention import MentionSource
from litgleaner.domain.reading import Annotation


def index(ctx: AppContext, item: Annotation) -> None:
    source = MentionSource("annotation", item.id, item.paper_id)
    if item.body and item.body.strip():
        paper_mentions.index(ctx, source, ((item.page, item.body),))
    else:
        ctx.store.mentions.replace(source, ())


def edit_annotation(ctx: AppContext, annotation_id: str, body: str | None) -> None:
    with ctx.store.atomic():
        if not ctx.store.reader.update_annotation(annotation_id, body, ctx.now_iso()):
            raise NotFound(f"批注不存在：{annotation_id}")
        item = ctx.store.reader.get_annotation(annotation_id)
        assert item is not None
        index(ctx, item)


def remove_annotation(ctx: AppContext, annotation_id: str) -> None:
    with ctx.store.atomic():
        item = ctx.store.reader.get_annotation(annotation_id)
        if item is None or not ctx.store.reader.delete_annotation(annotation_id, ctx.now_iso()):
            raise NotFound(f"批注不存在：{annotation_id}")
        ctx.store.mentions.replace(MentionSource("annotation", item.id, item.paper_id), ())
