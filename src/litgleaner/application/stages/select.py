"""选文阶段：生成不可变的 Digest。内容一旦生成，后续改分数也不会变。"""

from collections.abc import Iterable, Mapping
from math import ceil
from typing import Any

from ulid import ULID

from litgleaner.application import digest_metadata, digest_review
from litgleaner.application.cards import build_card
from litgleaner.application.context import AppContext
from litgleaner.application.stages.base import Stage
from litgleaner.application.topics import active_topics
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.routing import Route, expand_topics, schedule_slot
from litgleaner.domain.topic import Topic
from litgleaner.ports.store import DigestItem, DigestRecord, JobSpec, RankQuery, ScoredAssessment


def _candidates(ctx: AppContext, route: Route, topic: Topic) -> tuple[ScoredAssessment, ...]:
    if route.kind == "review":
        return digest_review.overdue(ctx, route, topic)
    rubric = ctx.rubrics[topic.rubric]
    overloaded = len(ctx.store.reader.papers_with_status("queued")) > route.backlog_threshold
    tiers = ("must_read",) if overloaded and "must_read" in route.tiers else route.tiers
    limit = max(1, ceil(route.limit * route.backlog_scale)) if overloaded else route.limit
    return ctx.store.judgments.rank_candidates(
        RankQuery(
            topic_id=topic.id,
            topic_hash=topic.topic_hash,
            semantic_hash=rubric.semantic_hash,
            policy_hash=ctx.rubric_policy_hash(rubric),
            tiers=tiers,
            channel=route.channel,
            limit=limit,
        )
    )


def _route_topics(ctx: AppContext, route: Route) -> tuple[Topic, ...]:
    channel = ctx.channels.get(route.channel)
    if channel is None:
        return ()
    if route.kind == "review" and channel.visibility != "private":
        return ()
    topics = expand_topics(route.topic, active_topics(ctx))
    if channel.visibility == "public":
        return tuple(topic for topic in topics if topic.public)
    return topics


def _metadata(
    ctx: AppContext,
    route: Route,
    topic: Topic,
    period: str,
    found: tuple[ScoredAssessment, ...],
) -> digest_metadata.DigestMetadata:
    key = "plans/" + stable_hash([route.id, topic.id, period])
    if digest_metadata.exists(ctx, key):
        return digest_metadata.load(ctx, key)
    metadata = digest_metadata.DigestMetadata(
        kind=route.kind,
        backlog_count=len(ctx.store.reader.papers_with_status("queued")),
        review=digest_review.build(ctx, route, topic, found) if route.kind == "review" else None,
    )
    digest_metadata.save(ctx, key, metadata)
    return metadata


class SelectStage(Stage):
    name = "select"

    def plan(self, ctx: AppContext) -> Iterable[JobSpec]:
        for route in ctx.routes:
            slot = schedule_slot(route.schedule, ctx.clock(), ctx.settings.timezone)
            if slot is None:
                continue
            for topic in _route_topics(ctx, route):
                if ctx.store.outputs.digest_exists(route.id, topic.id, slot):
                    continue
                found = _candidates(ctx, route, topic)
                if found or route.kind == "review":
                    ids = stable_hash([item.assessment.id for item in found])
                    yield JobSpec(
                        key=f"select:{route.id}:{topic.id}:{slot}:{ids}",
                        stage=self.name,
                        payload={"route_id": route.id, "topic_id": topic.id, "period": slot},
                    )

    def process(self, ctx: AppContext, payload: Mapping[str, Any]) -> None:
        route = next(item for item in ctx.routes if item.id == payload["route_id"])
        topic = ctx.topics[payload["topic_id"]]
        period = payload["period"]
        if ctx.store.outputs.digest_exists(route.id, topic.id, period):
            return
        rubric = ctx.rubrics[topic.rubric]
        found = _candidates(ctx, route, topic)
        if not found and route.kind != "review":
            return
        # 能再次成为候选的已推论文，只有临时分推过、现已正式评估升级的
        upgraded = ctx.store.outputs.pushed_in_channel(
            route.channel, (scored.assessment.paper_id for scored in found)
        )
        items = [
            DigestItem(
                scored.assessment.paper_id,
                scored.provisional,
                build_card(ctx, scored, rubric, upgraded=scored.assessment.paper_id in upgraded),
            )
            for scored in found
        ]
        record = DigestRecord(str(ULID()), route.id, topic.id, route.channel, period)
        digest_metadata.save(ctx, record.id, _metadata(ctx, route, topic, period, found))
        ctx.store.outputs.create_digest(record, items, ctx.now_iso())
