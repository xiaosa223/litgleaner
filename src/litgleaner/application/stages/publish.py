"""发布阶段：宁可告警，也不重复推送。"""

from collections.abc import Iterable, Mapping
from typing import Any

from litgleaner.application import digest_metadata, public_review
from litgleaner.application.cards import card_from_dict
from litgleaner.application.context import AppContext, ChannelBinding
from litgleaner.application.library import paper_states
from litgleaner.application.stages.base import Stage
from litgleaner.domain.digest import DigestView, PaperCard, PublicCard, public_text, to_public_card
from litgleaner.domain.errors import PermanentError, TransientError
from litgleaner.ports.publisher import Rendered
from litgleaner.ports.store import DigestRecord, JobSpec


def digest_view(ctx: AppContext, digest: DigestRecord, channel: ChannelBinding) -> DigestView:
    """公开渠道只有白名单字段，也不带用户的操作状态。"""
    topic = ctx.topics.get(digest.topic_id)
    topic_name = topic.name if topic else digest.topic_id
    cards: list[PaperCard | PublicCard] = [
        card_from_dict(data) for data in ctx.store.outputs.digest_cards(digest.id)
    ]
    frozen = digest_metadata.load(ctx, digest.id)
    if channel.visibility == "public":
        topic_name = public_text(topic_name)
        if frozen.kind == "review":
            cards = []
        else:
            if topic is None or not topic.public:
                raise PermanentError("该主题未允许公开发布")
            cards = [to_public_card(card) for card in cards if isinstance(card, PaperCard)]
    metadata = frozen if channel.visibility == "private" else None
    return DigestView(
        digest_id=digest.id,
        topic_name=topic_name,
        period=digest.period,
        visibility=channel.visibility,
        cards=tuple(cards),
        states=paper_states(ctx, [c.paper_id for c in cards if isinstance(c, PaperCard)]),
        kind=metadata.kind if metadata else "digest",
        backlog_count=metadata.backlog_count if metadata else 0,
        review=metadata.review if metadata else None,
    )


def rerender(ctx: AppContext, digest_id: str, channel: str) -> Rendered | None:
    """按最新的操作状态重新渲染一份已推送的内容，用于更新渠道里的卡片。"""
    digest = ctx.store.outputs.get_digest(digest_id)
    binding = ctx.channels.get(channel)
    if digest is None or binding is None:
        return None
    return binding.renderer.render(digest_view(ctx, digest, binding))


def publish_job_key(digest_id: str, channel: str) -> str:
    return f"publish:{digest_id}:{channel}"


class PublishStage(Stage):
    name = "publish"

    def plan(self, ctx: AppContext) -> Iterable[JobSpec]:
        for digest_id, channel in ctx.store.outputs.undelivered():
            if channel in ctx.channels:
                yield JobSpec(
                    key=publish_job_key(digest_id, channel),
                    stage=self.name,
                    payload={"digest_id": digest_id, "channel": channel},
                )

    def process(self, ctx: AppContext, payload: Mapping[str, Any]) -> None:
        digest_id, name = payload["digest_id"], payload["channel"]
        status = ctx.store.outputs.delivery_status(digest_id, name)
        if status in {"sent", "pending_review", "rejected"}:
            return
        digest = ctx.store.outputs.get_digest(digest_id)
        if digest is None:
            raise ValueError(f"Digest 不存在：{digest_id}")
        channel = ctx.channels[name]
        if channel.visibility == "public" and status == "sending":
            raise PermanentError("公开发送结果未知，请先人工确认")
        if (
            channel.visibility != "private"
            and digest_metadata.load(ctx, digest.id).kind == "review"
        ):
            raise PermanentError("周回顾仅能发送到私有渠道")
        rendered = channel.renderer.render(digest_view(ctx, digest, channel))
        if channel.visibility == "public":
            public_review.enqueue(ctx, digest, name, rendered)
            return
        if not ctx.store.outputs.claim_delivery(digest_id, name, ctx.now_iso()):
            raise PermanentError(
                f"{name} 上次发送结果未知，未自动重发。确认后执行 litgleaner delivery resolve"
            )
        try:
            receipt = channel.publisher.publish(rendered)
        except (TransientError, PermanentError) as error:
            ctx.store.outputs.set_delivery(
                digest_id, name, "failed", ctx.now_iso(), error=str(error)[:500]
            )
            raise
        ctx.store.outputs.set_delivery(
            digest_id, name, "sent", ctx.now_iso(), external_id=receipt.external_id
        )
