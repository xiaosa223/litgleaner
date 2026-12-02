import json
from collections import defaultdict
from collections.abc import Iterable, Mapping

from litgleaner.application import answers, guide_input, learning, principle
from litgleaner.application.concept_links import group_members
from litgleaner.application.reading_memory import guide_peers_from
from litgleaner.application.stale_inputs import StaleInputs
from litgleaner.domain.concept_links import canonical_map, latest_decisions
from litgleaner.domain.concept_status import READ_STATUSES
from litgleaner.domain.errors import NotFound
from litgleaner.domain.guidance import AnswerCard, Guide
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.knowledge import ConceptOccurrence
from litgleaner.domain.mastery import MasteryEvent, MasteryState
from litgleaner.domain.stale import StaleItem, item


def _first_answer_times(cards: Iterable[AnswerCard], guides: Mapping[str, Guide]) -> dict[str, str]:
    guide_answers: list[tuple[str, int, str]] = []
    recalls: dict[str, str] = {}
    for card in cards:
        if card.explanation_id is not None:
            guide_answers.append((card.explanation_id, card.question_index, card.created_at))
        if card.concept_id is not None:
            recalls[card.concept_id] = min(
                recalls.get(card.concept_id, card.created_at), card.created_at
            )
    return learning.first_answer_times(guide_answers, guides, recalls)


def _latest(cards: Iterable[AnswerCard]) -> tuple[AnswerCard, ...]:
    newest: dict[tuple[str | None, int, str | None, str | None], AnswerCard] = {}
    for card in cards:
        key = (card.explanation_id, card.question_index, card.concept_id, card.review_key)
        previous = newest.get(key)
        if previous is None or previous.revision < card.revision:
            newest[key] = card
    return tuple(sorted(newest.values(), key=lambda row: (row.created_at, row.id), reverse=True))


class _LearningInputs:
    def __init__(self, basis: StaleInputs) -> None:
        self.basis = basis
        data = basis.snapshot.learning
        self.guides = {row.id: row for row in data.guides}
        self.evaluations = {row.card_id: row for row in data.evaluations}
        self.concepts = {row.id: row for row in data.concepts}
        self.cards = {row.id: row for row in basis.snapshot.answer_cards}
        self.by_paper: dict[str, list[ConceptOccurrence]] = defaultdict(list)
        self.by_concept: dict[str, list[ConceptOccurrence]] = defaultdict(list)
        for row in sorted(data.occurrences, key=lambda row: (row.created_at, row.paper_id)):
            self.by_paper[row.paper_id].append(row)
            self.by_concept[row.concept_id].append(row)
        events: dict[str, list[MasteryEvent]] = defaultdict(list)
        for event in data.events:
            events[event.concept_id].append(event)
        self.events = {cid: tuple(rows) for cid, rows in events.items()}
        self.mapping = canonical_map(data.merges, latest_decisions(data.decisions))
        self.answered = _first_answer_times(self.cards.values(), self.guides)
        latest = _latest(self.cards.values())[: learning.REVIEW_SCAN]
        titles = {row.paper_id: basis.papers[row.paper_id].title for row in latest}
        self.user_answers = learning.group_answers(
            latest, self.guides, self.evaluations, titles, self.mapping
        )
        self.read = {
            pid for pid, row in basis.snapshot.reading.items() if row.status in READ_STATUSES
        }
        self.known_states = self._states(self.events)
        self.active_topics = basis.active_topics()
        self.relevant: dict[str, list[str]] = defaultdict(list)
        for triage in basis.snapshot.triages:
            if triage.relevant:
                self.relevant[triage.paper_id].append(triage.topic_id)

    def _states(self, ids: Iterable[str], paper_id: str | None = None) -> dict[str, MasteryState]:
        members = group_members(self.mapping, ids)
        seen = frozenset(
            cid
            for cid in {member for group in members.values() for member in group}
            if any(
                row.paper_id in self.read and row.paper_id != paper_id
                for row in self.by_concept[cid]
            )
        )
        return learning.mastery_states(members, self.events, seen, self.answered)

    def _source_titles(self, cid: str) -> list[str]:
        return [self.basis.papers[row.paper_id].title[:150] for row in self.by_concept[cid][:2]]

    def guide_fingerprint(self, paper_id: str) -> str:
        basis = self.basis
        paper, extraction = basis.papers.get(paper_id), basis.extractions.get(paper_id)
        if paper is None or extraction is None:
            raise ValueError("缺少导读的论文或提炼")
        ranked = guide_input.ranked_concepts(self.by_paper[paper_id], self.concepts)
        ids = {row.concept_id for row in ranked}
        concepts = guide_input.concept_inputs(
            ranked, self.concepts, self._states(ids, paper_id), self.user_answers
        )
        known = guide_input.known_inputs(
            {cid: state for cid, state in self.known_states.items() if cid not in ids},
            self.concepts.get,
            self._source_titles,
        )
        profile = guide_input.guide_topics(self.active_topics, self.relevant[paper_id])
        return guide_input.render_input(
            paper,
            basis.document(paper_id),
            basis.chunks(paper_id),
            extraction,
            concepts=concepts,
            known=known,
            profile=profile,
            peers=guide_peers_from(basis, paper_id),
            reading_language=basis.ctx.settings.reading_language,
        ).fingerprint

    def evaluation_fingerprint(self, card: AnswerCard) -> str:
        basis = self.basis
        paper_id = card.paper_id
        data = answers.render_evaluation_input(
            card,
            self.guides.get(card.explanation_id or ""),
            self.by_paper[paper_id],
            self.concepts,
            title=basis.papers[paper_id].title,
            doc=basis.document(paper_id),
            chunks=basis.chunks(paper_id),
        )
        return stable_hash(json.dumps(data, ensure_ascii=False))


def _guide_items(inputs: _LearningInputs) -> Iterable[StaleItem]:
    ctx = inputs.basis.ctx
    producer = guide_input.producer_version(ctx)
    fingerprints: dict[str, str | None] = {}
    for row in inputs.guides.values():
        if row.paper_id not in fingerprints:
            try:
                fingerprints[row.paper_id] = inputs.guide_fingerprint(row.paper_id)
            except ValueError:
                fingerprints[row.paper_id] = None
        reasons, unchecked = [], []
        if row.reading_language != ctx.settings.reading_language:
            reasons.append("阅读语言已变化")
        if producer is None:
            unchecked.append("当前未配置导读模型")
        elif row.producer_version != producer:
            reasons.append("导读模型、提示词或协议已变化")
        fingerprint = fingerprints[row.paper_id]
        if fingerprint is None:
            unchecked.append("当前导读输入缺失或无法读取")
        elif row.fingerprint != fingerprint:
            reasons.append("导读输入已变化")
        yield item("guide", row.id, row.paper_id, None, reasons=reasons, unchecked=unchecked)


def _evaluation_jobs(basis: StaleInputs) -> dict[tuple[str, str], set[tuple[str, str]]]:
    result: dict[tuple[str, str], set[tuple[str, str]]] = defaultdict(set)
    for payload in basis.snapshot.learning.evaluation_jobs:
        card, text = payload.get("card_id"), payload.get("inputs")
        producer, language = payload.get("producer_version"), payload.get("reading_language")
        if (
            isinstance(card, str)
            and isinstance(text, str)
            and isinstance(producer, str)
            and producer
            and isinstance(language, str)
            and language
        ):
            result[card, stable_hash(text)].add((producer, language))
    return result


def _evaluation_items(inputs: _LearningInputs) -> Iterable[StaleItem]:
    ctx = inputs.basis.ctx
    producer, route = answers.producer_version(ctx), ctx.llm.routes.get(answers.TASK)
    jobs = _evaluation_jobs(inputs.basis)
    for row in inputs.evaluations.values():
        reasons, unchecked = [], []
        if route is None:
            unchecked.append("当前未配置回答评价模型")
        elif row.prompt_version != route.prompt.version:
            reasons.append("回答评价提示词已变化")
        evidence = jobs.get((row.card_id, row.input_hash), set())
        if len(evidence) == 1:
            ((saved_producer, language),) = evidence
            if language != ctx.settings.reading_language:
                reasons.append("阅读语言已变化")
            if producer is not None and producer != saved_producer:
                reasons.append("回答评价模型、提示词或协议已变化")
        else:
            unchecked.append("缺少可确认的回答评价请求配置")
        card = inputs.cards.get(row.card_id)
        try:
            if card is None or inputs.evaluation_fingerprint(card) != row.input_hash:
                reasons.append("回答评价输入已变化或回答已移除")
        except (NotFound, ValueError):
            unchecked.append("当前回答评价输入缺失或无法读取")
        yield item(
            "answer_evaluation",
            row.id,
            card.paper_id if card else None,
            None,
            reasons=reasons,
            unchecked=unchecked,
        )


def check_learning(basis: StaleInputs) -> Iterable[StaleItem]:
    data = basis.snapshot.learning
    if data.guides or data.evaluations:
        inputs = _LearningInputs(basis)
        yield from _guide_items(inputs)
        yield from _evaluation_items(inputs)
    yield from _principle_items(basis)


def _principle_items(basis: StaleInputs) -> Iterable[StaleItem]:
    ctx = basis.ctx
    fingerprints: dict[str, str | None] = {}
    for row in basis.snapshot.learning.principles:
        reasons: list[str] = []
        unchecked: list[str] = []
        if row.reading_language != ctx.settings.reading_language:
            reasons.append("阅读语言已变化")
        if principle.TASK not in ctx.llm.routes:
            unchecked.append("缺少当前原理模型配置")
        else:
            if row.paper_id not in fingerprints:
                try:
                    fingerprints[row.paper_id] = principle.document_fingerprint(
                        ctx, basis.document(row.paper_id)
                    )
                except ValueError:
                    fingerprints[row.paper_id] = None
            if fingerprints[row.paper_id] is None:
                unchecked.append("缺少当前文档归档")
            elif fingerprints[row.paper_id] != row.fingerprint:
                reasons.append("原理分镜的文档、模型或输入规则已变化")
        yield item("principle", row.id, row.paper_id, None, reasons=reasons, unchecked=unchecked)
