from typing import Any

from ulid import ULID

from litgleaner.application.context import AppContext
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.identity import normalize_doi
from litgleaner.domain.query import plan_queries
from litgleaner.domain.topic import Topic


def _topic(ctx: AppContext, topic_id: str) -> Topic:
    topic = ctx.topics.get(topic_id)
    if topic is None:
        raise NotFound("主题不存在")
    return topic


def audit_coverage(ctx: AppContext, topic_id: str) -> dict[str, Any]:
    topic = _topic(ctx, topic_id)
    cohort = _cohort(ctx, topic)
    relevant = set(ctx.store.judgments.relevant_papers(topic_id, topic.topic_hash))
    seeds = _seeds(ctx, topic)
    missed = [seed for seed in seeds if not cohort.intersection(ctx.store.audit.resolve(seed))]
    rubric = ctx.rubrics[topic.rubric]
    assessed = {
        pid
        for pid in cohort
        if any(
            key.topic_hash == topic.topic_hash and key.semantic_hash == rubric.semantic_hash
            for key in ctx.store.judgments.assessment_keys(pid, topic_id)
        )
    }
    recommended = cohort.intersection(ctx.store.audit.recommended(topic_id))
    return {
        "surveyed": ctx.store.audit.surveyed(topic_id),
        "discovered": len(cohort),
        "triaged_in": len(relevant),
        "extracted": sum(ctx.store.papers.get_extraction(pid) is not None for pid in cohort),
        "assessed": len(assessed),
        "recommended": len(recommended),
        "seed_total": len(seeds),
        "seed_hits": len(seeds) - len(missed),
        "missed_seeds": missed,
    }


def _cohort(ctx: AppContext, topic: Topic) -> set[str]:
    queries = plan_queries((topic,), ctx.journal_sets)
    discovered = ctx.store.audit.discovered(tuple(query.hash for query in queries))
    return set(ctx.store.audit.cohort(topic.id, topic.topic_hash)) | set(discovered)


def _seeds(ctx: AppContext, topic: Topic) -> tuple[str, ...]:
    values = [
        normalize_doi(value) or value for value in (*topic.seeds.dois, *topic.seeds.anchor_dois)
    ]
    if topic.seeds.collection and ctx.seed_reader is not None:
        values.extend(
            entry.doi or entry.preprint_id or entry.title
            for entry in ctx.seed_reader.read_collection(topic.seeds.collection)
        )
    return tuple(dict.fromkeys(value for value in values if value.strip()))


def audit_gate_drops(ctx: AppContext, topic_id: str, limit: int = 50) -> list[dict[str, Any]]:
    topic = _topic(ctx, topic_id)
    rubric = ctx.rubrics[topic.rubric]
    gates = {gate.dimension for gate in rubric.gates}
    result: list[dict[str, Any]] = []
    for pid in ctx.store.audit.cohort(topic_id, topic.topic_hash):
        scores = [
            item
            for item in ctx.store.judgments.scored_for_paper(pid)
            if item.assessment.topic_id == topic_id
            and item.assessment.topic_hash == topic.topic_hash
            and item.assessment.semantic_hash == rubric.semantic_hash
            and item.policy_hash == ctx.rubric_policy_hash(rubric)
        ]
        if not scores:
            continue
        scored = max(scores, key=lambda item: item.assessment.id)
        if scored.tier != rubric.fallback_tier or not gates.intersection(scored.undetermined):
            continue
        paper = ctx.store.papers.get(pid)
        if paper:
            aliases = {alias.scheme: alias.value for alias in ctx.store.papers.aliases_of(pid)}
            result.append(
                {
                    "paper_id": pid,
                    "title": paper.title,
                    "doi": aliases.get("doi"),
                    "score": scored.score,
                    "undetermined": list(scored.undetermined),
                }
            )
        if len(result) >= limit:
            break
    return result


def _reason(ctx: AppContext, topic: Topic, pid: str | None) -> str:
    if pid is None or pid not in _cohort(ctx, topic):
        return "not_discovered"
    if pid in ctx.store.audit.recommended(topic.id):
        return "already_recommended"
    if pid not in ctx.store.judgments.relevant_papers(topic.id, topic.topic_hash):
        return "filtered_triage"
    fulltext = ctx.store.papers.get_fulltext(pid)
    if fulltext is None or fulltext.status not in {"parsed", "available"}:
        return "missing_fulltext"
    if any(row["paper_id"] == pid for row in audit_gate_drops(ctx, topic.id, 100000)):
        return "gate_undetermined"
    return "below_tier"


def audit_miss(ctx: AppContext, topic_id: str, identifier: str) -> dict[str, Any]:
    topic = _topic(ctx, topic_id)
    identifier = identifier.strip()
    if not identifier or len(identifier) > 500:
        raise InvalidRequest("请输入有效的论文标识或标题")
    found = ctx.store.audit.resolve(identifier)
    if len(found) > 1:
        raise InvalidRequest("标题匹配多篇论文，请使用完整标识")
    pid = found[0] if found else None
    record = {
        "id": str(ULID()),
        "topic_id": topic_id,
        "identifier": identifier,
        "reason": _reason(ctx, topic, pid),
        "detail": pid or "未找到论文",
        "created_at": ctx.now_iso(),
    }
    ctx.store.audit.add_miss(record)
    return {**record, "miss_logs": ctx.store.audit.miss_logs(topic_id)}
