"""导读输入：只含这篇论文的关键概念及其掌握状态、用户写过的原话、可作类比的已掌握概念。

指纹覆盖实际发送的全部内容；知识库、原文或画像变化后指纹随之变化，但不会自动重新生成。
"""

import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from litgleaner.application import learning
from litgleaner.application.context import AppContext
from litgleaner.application.documents import load_document
from litgleaner.application.qa_context import select_context
from litgleaner.application.reading_memory import guide_peers
from litgleaner.application.topics import active_topics
from litgleaner.domain.chunker import ChunkedDocument, chunk_document
from litgleaner.domain.document import NormalizedDocument
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.guidance import GUIDE_SCHEMA_VERSION, treatment_for
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.knowledge import Concept, ConceptOccurrence
from litgleaner.domain.mastery import MasteryState
from litgleaner.domain.paper import Paper
from litgleaner.domain.sections import split_sections
from litgleaner.domain.topic import Topic
from litgleaner.ports.store import Extraction

TASK = "guide"
MAX_CONCEPTS = 8
MAX_KNOWN = 20
SOURCE_TOKENS = 2500
_ROLE_ORDER = {"core": 0, "prerequisite": 1, "mentioned": 2}
_EXTRACTED = ("summary", "innovation", "conclusion", "problem", "prior_gap", "approach", "method")


@dataclass(frozen=True)
class GuideInput:
    paper_id: str
    data: Mapping[str, Any]
    text: str
    fingerprint: str
    concept_ids: tuple[str, ...]
    known_ids: tuple[str, ...]
    goal_ids: tuple[str, ...]
    knowledge_empty: bool


def producer_version(ctx: AppContext) -> str | None:
    route = ctx.llm.routes.get(TASK)
    if route is None:
        return None
    return stable_hash(
        {"model": route.model, "prompt": route.prompt.version, "schema": GUIDE_SCHEMA_VERSION}
    )


def document(ctx: AppContext, paper_id: str) -> NormalizedDocument:
    if ctx.store.papers.get(paper_id) is None:
        raise NotFound("论文不存在")
    state = ctx.store.papers.get_fulltext(paper_id)
    if state is None or state.doc_key is None:
        raise InvalidRequest("这篇论文还没有解析出正文，导读要等解析完成")
    return load_document(ctx, state.doc_key)


def guide_topics(
    active: Mapping[str, Topic], relevant_ids: Iterable[str]
) -> tuple[tuple[Topic, ...], str]:
    """初筛判为相关的课题优先；用户自己上传、没初筛过的论文给全部课题，但标明相关性未知。"""
    relevant = [active[topic_id] for topic_id in relevant_ids if topic_id in active]
    if relevant:
        return tuple(relevant)[:2], "relevant"
    return tuple(active.values())[:2], "unknown" if active else "none"


def _extracted(extraction: Extraction | None) -> dict[str, str]:
    if extraction is None:
        return {}
    result: dict[str, str] = {}
    for key in _EXTRACTED:
        value = extraction.data.get(key)
        text = value.get("text") if isinstance(value, Mapping) else value
        if isinstance(text, str) and text.strip():
            result[key] = text.strip()[:800]
    return result


def ranked_concepts(
    occurrences: Iterable[ConceptOccurrence], concepts: Mapping[str, Concept]
) -> list[ConceptOccurrence]:
    return sorted(
        (row for row in occurrences if row.concept_id in concepts),
        key=lambda row: (
            _ROLE_ORDER.get(row.role, 3),
            concepts[row.concept_id].name,
            row.concept_id,
        ),
    )[:MAX_CONCEPTS]


def concept_inputs(
    items: Iterable[ConceptOccurrence],
    concepts: Mapping[str, Concept],
    states: Mapping[str, MasteryState],
    answers: Mapping[str, tuple[learning.UserAnswer, ...]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for occurrence in items:
        concept_id = occurrence.concept_id
        level = states[concept_id].level
        rows.append(
            {
                "concept_id": concept_id,
                "name": concepts[concept_id].name,
                "role": occurrence.role,
                "level": level,
                "treatment": treatment_for(level),
                "definition": occurrence.definition if occurrence.verified else None,
                "page": occurrence.page,
                "user_words": [a.text[:300] for a in answers.get(concept_id, ()) if a.trustworthy][
                    :2
                ],
            }
        )
    return rows


def known_inputs(
    states: Mapping[str, MasteryState],
    get_concept: Callable[[str], Concept | None],
    source_titles: Callable[[str], list[str]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for cid in sorted(states, key=lambda cid: (-states[cid].level, cid)):
        concept = get_concept(cid)
        if concept is not None and states[cid].level >= 2 and len(rows) < MAX_KNOWN:
            rows.append(
                {
                    "concept_id": cid,
                    "name": concept.name,
                    "level": states[cid].level,
                    "learned_in": source_titles(cid),
                }
            )
    return rows


def _source_titles(ctx: AppContext, concept_id: str) -> list[str]:
    titles: list[str] = []
    for occurrence in ctx.store.knowledge.occurrences(concept_id)[:2]:
        paper = ctx.store.papers.get(occurrence.paper_id)
        if paper is not None:
            titles.append(paper.title[:150])
    return titles


def _sections(doc: NormalizedDocument) -> list[str]:
    names = [" / ".join(section.path) for section in split_sections(doc) if section.path]
    return list(dict.fromkeys(name[:200] for name in names))[:30]


def _require_extraction(ctx: AppContext, paper_id: str) -> Extraction:
    """导读要讲关键概念，概念来自要点提炼；没有提炼结果时先等，不生成空泛导读。"""
    if (extraction := ctx.store.papers.get_extraction(paper_id)) is not None:
        return extraction
    if "extract" not in ctx.llm.routes:
        raise InvalidRequest("导读要用到“提炼要点”找出的关键概念，请先在设置里给“提炼要点”配置模型")
    raise InvalidRequest("正在提炼这篇论文的要点和关键概念，完成后就能生成导读")


def prepare(ctx: AppContext, paper_id: str) -> GuideInput:
    doc = document(ctx, paper_id)
    extraction = _require_extraction(ctx, paper_id)
    paper = ctx.store.papers.get(paper_id)
    assert paper is not None  # document() 已检查
    occurrences = ctx.store.knowledge.for_paper(paper_id)
    names = ctx.store.knowledge.get_many(row.concept_id for row in occurrences)
    ranked = ranked_concepts(occurrences, names)
    ids = {row.concept_id for row in ranked}
    states = learning.states(ctx, ids, before_paper=paper_id)
    concepts = concept_inputs(ranked, names, states, learning.answers_by_concept(ctx))
    candidates = set(ctx.store.learning.concepts_with_events()) - ids
    known = known_inputs(
        learning.states(ctx, candidates),
        ctx.store.knowledge.get,
        lambda cid: _source_titles(ctx, cid),
    )
    profile = guide_topics(
        active_topics(ctx),
        (topic_id for topic_id, _ in ctx.store.judgments.relevant_topics(paper_id)),
    )
    return render_input(
        paper,
        doc,
        chunk_document(doc, ctx.settings.chunker),
        extraction,
        concepts=concepts,
        known=known,
        profile=profile,
        peers=guide_peers(ctx, paper_id),
        reading_language=ctx.settings.reading_language,
    )


def render_input(
    paper: Paper,
    doc: NormalizedDocument,
    chunks: ChunkedDocument,
    extraction: Extraction,
    *,
    concepts: list[dict[str, Any]],
    known: list[dict[str, Any]],
    profile: tuple[tuple[Topic, ...], str],
    peers: list[dict[str, str | None]],
    reading_language: str,
) -> GuideInput:
    topics, profile_match = profile
    query = " ".join([paper.title, *(row["name"] for row in concepts), "method approach"])
    sources = select_context(doc, chunks, query, token_budget=SOURCE_TOKENS)
    data: dict[str, Any] = {
        "paper": {"title": paper.title, "abstract": (paper.abstract or "")[:1500]},
        "extraction": _extracted(extraction),
        "concepts": concepts,
        "known_concepts": known,
        "verified_library_peers": peers,
        "knowledge_empty": not known and all(row["level"] <= 1 for row in concepts),
        "research_profile": "\n\n".join(topic.profile_text() for topic in topics)[:1500],
        "profile_match": profile_match,
        "goals": [{"id": g.id, "text": g.text} for topic in topics for g in topic.goals][:10],
        "sections": _sections(doc),
        "paper_sources": sources.text,
        "reading_language": reading_language,
    }
    return GuideInput(
        paper.id,
        data,
        json.dumps(data, ensure_ascii=False),
        stable_hash(data),
        tuple(row["concept_id"] for row in concepts),
        tuple(row["concept_id"] for row in known),
        tuple(goal["id"] for goal in data["goals"]),
        bool(data["knowledge_empty"]),
    )
