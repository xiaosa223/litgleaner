from typing import Any

from ulid import ULID

from litgleaner.application.context import AppContext
from litgleaner.domain.errors import InvalidRequest, NotFound, PermanentError, TransientError
from litgleaner.ports.publisher import Rendered
from litgleaner.ports.store import DigestRecord


def enqueue(ctx: AppContext, digest: DigestRecord, channel: str, rendered: Rendered) -> None:
    ctx.store.public_reviews.enqueue(
        {
            "id": str(ULID()),
            "digest_id": digest.id,
            "channel": channel,
            "topic_id": digest.topic_id,
            "rendered_title": rendered.title,
            "rendered_body": rendered.body,
            "status": "pending",
            "created_at": ctx.now_iso(),
            "decided_at": None,
        }
    )


def list_reviews(ctx: AppContext, status: str = "pending") -> list[dict[str, Any]]:
    if status not in {"pending", "approved", "rejected", "all"}:
        raise InvalidRequest("审核状态无效")
    return ctx.store.public_reviews.list(status)


def decide(ctx: AppContext, review_id: str, approve: bool) -> dict[str, Any]:
    record = ctx.store.public_reviews.get(review_id)
    if record is None:
        raise NotFound("审核记录不存在")
    target = "approved" if approve else "rejected"
    if record["status"] == target:
        return record
    if record["status"] != "pending":
        raise InvalidRequest("审核已经结束")
    binding = ctx.channels.get(record["channel"])
    topic = ctx.topics.get(record["topic_id"])
    if approve and (
        binding is None or binding.visibility != "public" or not topic or not topic.public
    ):
        raise InvalidRequest("公开渠道或主题已关闭，请拒绝本次发布")
    if not ctx.store.public_reviews.claim(review_id, ctx.now_iso()):
        raise InvalidRequest("发送中或上次发送结果未知，请先人工核对")
    external_id = None
    if approve and binding is not None:
        try:
            receipt = binding.publisher.publish(
                Rendered(record["rendered_title"], record["rendered_body"])
            )
            external_id = receipt.external_id
        except (TransientError, PermanentError):
            ctx.store.public_reviews.release(review_id)
            raise
    with ctx.store.atomic():
        ctx.store.public_reviews.decide(review_id, target, ctx.now_iso())
        ctx.store.outputs.set_delivery(
            record["digest_id"],
            record["channel"],
            "sent" if approve else "rejected",
            ctx.now_iso(),
            external_id=external_id,
        )
    return {**record, "status": target, "decided_at": ctx.now_iso()}
