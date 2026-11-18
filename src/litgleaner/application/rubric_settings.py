from dataclasses import dataclass

from pydantic import ValidationError

from litgleaner.application import rubric_ops
from litgleaner.application.context import AppContext
from litgleaner.domain.errors import InvalidRequest, ModelConfigurationRequired, NotFound
from litgleaner.domain.routing import expand_topics
from litgleaner.domain.rubric import BibliometricsConfig, LevelScale, Rubric
from litgleaner.domain.rubric_presets import DIMENSION_POOL, RUBRIC_PRESETS
from litgleaner.domain.topic import Topic
from litgleaner.ports.rubric_settings import (
    ReassessPreview,
    RubricCatalogView,
    RubricUpdateBody,
    TopicRubricView,
    VenueCatalogView,
)


def _topic(ctx: AppContext, topic_id: str) -> Topic:
    if (topic := ctx.topics.get(topic_id)) is None:
        raise NotFound(f"未找到主题：{topic_id}")
    return topic


def _shared_with(ctx: AppContext, topic: Topic) -> tuple[str, ...]:
    return tuple(
        sorted(t.id for t in ctx.topics.values() if t.id != topic.id and t.rubric == topic.rubric)
    )


def catalog(ctx: AppContext) -> RubricCatalogView:
    return RubricCatalogView(
        dimension_pool=DIMENSION_POOL,
        presets=RUBRIC_PRESETS,
        venue_count=len(ctx.venue_catalog.entries),
    )


def venues(ctx: AppContext) -> VenueCatalogView:
    entries = ctx.venue_catalog.entries
    return VenueCatalogView(total=len(entries), entries=entries[:100])


def view(ctx: AppContext, topic_id: str) -> TopicRubricView:
    topic = _topic(ctx, topic_id)
    preview = rubric_ops.reassess(ctx, topic_id, None, dry_run=True)
    return TopicRubricView(
        topic_id=topic_id,
        rubric=ctx.rubrics[topic.rubric],
        shared_with=_shared_with(ctx, topic),
        reassess=ReassessPreview(papers=preview.papers, estimated_usd=preview.estimated_usd),
        venue_count=len(ctx.venue_catalog.entries),
    )


def queue_reassessment(ctx: AppContext, topic_id: str) -> int:
    _topic(ctx, topic_id)
    pending = rubric_ops.reassess(ctx, topic_id, None, dry_run=True)
    if pending.papers and "assess" not in ctx.llm.routes:
        raise ModelConfigurationRequired("assess")
    return rubric_ops.reassess(ctx, topic_id, None, dry_run=False).papers


@dataclass(frozen=True)
class RubricChange:
    topic: Topic
    rubric: Rubric
    semantic_changed: bool
    policy_changed: bool


def _tier_keys(rubric: Rubric) -> set[str]:
    return {rubric.provisional.tier, *(tier.key for tier in rubric.tiers)}


def _check_route_tiers(ctx: AppContext, topic: Topic, before: Rubric, after: Rubric) -> None:
    removed = _tier_keys(before) - _tier_keys(after)
    for route in ctx.routes:
        if (required := removed.intersection(route.tiers)) and topic in expand_topics(
            route.topic, ctx.topics
        ):
            raise InvalidRequest(f"推送路由 {route.id} 仍引用等级：{', '.join(sorted(required))}")


def prepare_change(ctx: AppContext, topic_id: str, body: RubricUpdateBody) -> RubricChange:
    topic = _topic(ctx, topic_id)
    before = ctx.rubrics[topic.rubric]
    rubric = _updated_rubric(before, body)
    if rubric == before:
        return RubricChange(topic, before, False, False)
    _check_route_tiers(ctx, topic, before, rubric)
    target = topic.id if topic.rubric == "default" or _shared_with(ctx, topic) else topic.rubric
    if target != topic.rubric and any(t.rubric == target for t in ctx.topics.values()):
        raise InvalidRequest(f"准则标识 {target} 已被其他主题使用，不能覆盖")
    if target == "default":
        raise InvalidRequest("主题标识 default 与内置准则冲突，不能覆盖内置准则")
    return RubricChange(
        topic.model_copy(update={"rubric": target}),
        rubric.model_copy(update={"id": target}),
        before.semantic_hash != rubric.semantic_hash,
        ctx.rubric_policy_hash(before) != ctx.rubric_policy_hash(rubric),
    )


def _updated_rubric(before: Rubric, body: RubricUpdateBody) -> Rubric:
    bib = body.bibliometrics if body.bibliometrics != BibliometricsConfig() else None
    if before.bibliometrics == body.bibliometrics:
        bib = before.bibliometrics
    try:
        return Rubric(
            schema_version=2 if body.exclusions or bib is not None else before.schema_version,
            id=before.id,
            metric=before.metric,
            levels=LevelScale(min=0, max=body.levels_max),
            dimensions=body.dimensions,
            gates=body.gates,
            tiers=body.tiers,
            provisional=body.provisional,
            exclusions=body.exclusions,
            bibliometrics=bib,
        )
    except ValidationError as error:
        raise InvalidRequest(f"评分准则无效：{error.errors()[0]['msg']}") from error
