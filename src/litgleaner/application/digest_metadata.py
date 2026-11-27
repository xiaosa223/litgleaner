"""冻结不属于论文卡片的私有推送快照，复用现有对象存储。"""

import json
from dataclasses import asdict, dataclass
from typing import Literal

from litgleaner.application.context import AppContext
from litgleaner.domain.digest import ReviewDigest, ReviewRecall, ReviewStatement


@dataclass(frozen=True)
class DigestMetadata:
    kind: Literal["digest", "review"] = "digest"
    backlog_count: int = 0
    review: ReviewDigest | None = None


def _key(digest_id: str) -> str:
    return f"digests/{digest_id}/metadata.json"


def save(ctx: AppContext, digest_id: str, metadata: DigestMetadata) -> None:
    ctx.blobs.put(_key(digest_id), json.dumps(asdict(metadata), ensure_ascii=False).encode())


def exists(ctx: AppContext, digest_id: str) -> bool:
    return ctx.blobs.exists(_key(digest_id))


def load(ctx: AppContext, digest_id: str) -> DigestMetadata:
    key = _key(digest_id)
    if not ctx.blobs.exists(key):
        return DigestMetadata()
    data = json.loads(ctx.blobs.get(key))
    review = data.get("review")
    return DigestMetadata(
        kind=data["kind"],
        backlog_count=data["backlog_count"],
        review=ReviewDigest(
            pushed_count=review["pushed_count"],
            read_count=review["read_count"],
            overdue_ids=tuple(review["overdue_ids"]),
            statements=tuple(
                ReviewStatement(item["text"], tuple(item["paper_ids"]))
                for item in review["statements"]
            ),
            recalls=tuple(ReviewRecall(**item) for item in review["recalls"]),
        )
        if review
        else None,
    )
