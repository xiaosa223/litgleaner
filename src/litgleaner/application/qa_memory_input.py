"""问答在排队时冻结完整有界消息，实际发送记忆才参与后续失效核验。"""

import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any

from litgleaner.application import qa_canvas, qa_canvas_excerpts
from litgleaner.application.context import AppContext
from litgleaner.application.qa_bibliography import Bibliography, bibliography
from litgleaner.application.qa_context import TOKEN_BUDGET, qa_token_count, validate_selection
from litgleaner.application.qa_memory_retrieval import QARetrieval, collect
from litgleaner.application.qa_schema import ANSWER_SCHEMA
from litgleaner.application.stale_inputs import StaleInputs
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.evidence import clean_untrusted, wrap_untrusted
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.language import language_name
from litgleaner.domain.qa import QAAttachment, Question
from litgleaner.domain.qa_memory import CONTRACT, QASource
from litgleaner.ports.llm import LLMImage

_HISTORY_TOKEN_BUDGET = 600
_HISTORY_LIMIT = 4
_HISTORY_PURPOSE = "仅用于理解同一会话的连续追问；历史回答不是证据，引用只能来自本轮 sources。"


def producer_version(ctx: AppContext) -> str | None:
    route = ctx.llm.routes.get("ask")
    return (
        None
        if route is None
        else stable_hash(
            {
                "contract": CONTRACT,
                "schema": ANSWER_SCHEMA,
                "prompt": route.prompt.version,
                "model": route.model,
                "provider": route.provider_version,
            }
        )
    )


def research_profile(basis: StaleInputs) -> str:
    return "\n\n".join(topic.profile_text() for topic in basis.active_topics().values())[:500]


def attachment_dict(item: QAAttachment) -> dict[str, str]:
    result = {"name": item.name, "media_type": item.media_type, "kind": item.kind}
    if item.content:
        result["content"] = item.content
    return result


@dataclass
class _Builder:
    question: Question
    basis: StaleInputs
    system: str
    profile: str
    budget: int = TOKEN_BUDGET
    sources: list[QASource] = field(default_factory=list)
    relations: list[dict[str, Any]] = field(default_factory=list)
    backgrounds: dict[str, Mapping[str, Any]] = field(default_factory=dict)
    history: list[dict[str, Any]] = field(default_factory=list)
    paper_metadata: dict[str, Bibliography] = field(default_factory=dict)
    canvas: dict[str, Any] | None = None
    canvas_notes: list[dict[str, Any]] = field(default_factory=list)
    canvas_excerpts: list[dict[str, Any]] = field(default_factory=list)

    def data(
        self,
        sources: list[QASource],
        relations: list[dict[str, Any]],
        backgrounds: Mapping[str, Mapping[str, Any]],
    ) -> dict[str, Any]:
        ids = {source.paper_id for source in sources}
        ids.update(item["paper_id"] for item in self.canvas_excerpts)
        if self.question.paper_id is not None:
            ids.add(self.question.paper_id)
        data: dict[str, Any] = {
            "paper_id": self.question.paper_id,
            "question": self.question.text,
            "selection": self.question.selection,
            "research_profile": self.profile,
            "papers": {id_: self.basis.papers[id_].title for id_ in sorted(ids)},
            "sources": [asdict(source) for source in sources],
            "relations": [
                {key: r[key] for key in ("id", "paper_a", "paper_b", "kind", "explanation")}
                for r in relations
            ],
            "model_backgrounds": {
                id_: dict(data.get("fields", {})) for id_, data in backgrounds.items()
            },
        }
        if self.question.attachments:
            data["attachments"] = [attachment_dict(item) for item in self.question.attachments]
        if self.history:
            data["conversation_history"] = {"purpose": _HISTORY_PURPOSE, "turns": self.history}
        if self.paper_metadata:
            data["paper_metadata"] = self.paper_metadata
        if self.canvas is not None:
            data["canvas"] = self.canvas
            data["canvas_notes"] = self.canvas_notes
            data["canvas_excerpts"] = self.canvas_excerpts
        return data

    def fits(
        self,
        sources: list[QASource],
        relations: list[dict[str, Any]],
        backgrounds: Mapping[str, Mapping[str, Any]],
        *,
        limit: int = TOKEN_BUDGET,
    ) -> bool:
        text = clean_untrusted(
            json.dumps(
                self.data(sources, relations, backgrounds), ensure_ascii=False, sort_keys=True
            )
        )
        return qa_token_count(self.system + wrap_untrusted(text)) <= min(limit, self.budget)

    def add(self, source: QASource, *, limit: int = TOKEN_BUDGET) -> bool:
        if source.id in {item.id for item in self.sources}:
            return True
        if not self.fits([*self.sources, source], self.relations, self.backgrounds, limit=limit):
            return False
        self.sources.append(source)
        return True

    def add_bibliography(self, paper_id: str) -> None:
        if record := bibliography(self.basis, paper_id):
            self.paper_metadata[paper_id] = record
            if not self.fits(self.sources, self.relations, self.backgrounds):
                del self.paper_metadata[paper_id]


def _canvas(builder: _Builder) -> None:
    builder.canvas = qa_canvas.scope(builder.basis, builder.question)
    if builder.question.canvas_id is None:
        return
    if not builder.fits(builder.sources, builder.relations, builder.backgrounds):
        raise InvalidRequest("画布标题与问题超过问答输入预算")
    _canvas_excerpts(builder, builder.question.canvas_id)
    for note in qa_canvas.records(builder.basis, builder.question.canvas_id):
        builder.canvas_notes.append(note)
        if not builder.fits(builder.sources, builder.relations, builder.backgrounds, limit=3000):
            builder.canvas_notes.pop()


def _canvas_excerpts(builder: _Builder, canvas_id: str) -> None:
    for source in qa_canvas_excerpts.fulltext(builder.basis, canvas_id):
        builder.add(source, limit=3000)
    for excerpt in qa_canvas_excerpts.abstracts(builder.basis, canvas_id):
        builder.canvas_excerpts.append(excerpt)
        if not builder.fits(builder.sources, builder.relations, builder.backgrounds, limit=3000):
            builder.canvas_excerpts.pop()


def _main(builder: _Builder, found: QARetrieval) -> None:
    question, basis = builder.question, builder.basis
    assert question.paper_id is not None
    if question.selection is not None:
        source = QASource(
            f"selection:{question.paper_id}",
            question.paper_id,
            "author",
            question.selection,
            question.page,
            basis.snapshot.fulltexts[question.paper_id].doc_key,
        )
        if not builder.add(source):
            raise InvalidRequest("问答输入过长，无法容纳选区，请缩小范围后重新提问")
    builder.add_bibliography(question.paper_id)
    memory = found.relations or any(
        s.paper_id != question.paper_id or s.kind != "author" for s in found.sources
    )
    limit = builder.budget - 1000 if memory else builder.budget
    for source in found.sources:
        if (
            source.paper_id == question.paper_id
            and source.kind == "author"
            and not source.id.startswith("relation:")
        ):
            builder.add(source, limit=limit)


def _memory(builder: _Builder, found: QARetrieval) -> None:
    by_id = {source.id: source for source in found.sources}
    for relation in found.relations:
        ids = (
            f"relation:{relation.id}:{relation.paper_a}",
            f"relation:{relation.id}:{relation.paper_b}",
        )
        if not all(id_ in by_id for id_ in ids):
            continue
        added = [by_id[id_] for id_ in ids if by_id[id_] not in builder.sources]
        records = [*builder.relations, relation.model_dump(mode="json")]
        if builder.fits([*builder.sources, *added], records, builder.backgrounds):
            builder.sources.extend(added)
            builder.relations = records
    candidates = sorted(
        found.sources,
        key=lambda s: (
            s.paper_id == builder.question.paper_id and s.kind == "author",
            s.kind == "question",
        ),
    )
    for source in candidates:
        if not source.id.startswith("relation:"):
            builder.add(source)
    sent_ids = {source.paper_id for source in builder.sources}
    for paper_id in dict.fromkeys(source.paper_id for source in builder.sources):
        if paper_id != builder.question.paper_id:
            builder.add_bibliography(paper_id)
    for id_, record in sorted(found.backgrounds.items()):
        if id_ in sent_ids:
            backgrounds = {**builder.backgrounds, id_: record}
            if builder.fits(builder.sources, builder.relations, backgrounds):
                builder.backgrounds = backgrounds


def _excerpt(text: str, tokens: int) -> tuple[str, bool]:
    if qa_token_count(text) <= tokens:
        return text, False
    low, high = 0, len(text)
    while low < high:
        middle = (low + high + 1) // 2
        if qa_token_count(text[:middle] + "…") <= tokens:
            low = middle
        else:
            high = middle - 1
    return text[:low] + "…", True


def _history_turns(ctx: AppContext, question: Question) -> list[dict[str, Any]]:
    """只读同篇最近已完成的对话；历史作为语义线索，不加入规范证据清单。"""
    turns: list[dict[str, Any]] = []
    for previous in reversed(
        ctx.store.qa.completed_questions(
            question.thread_id, (question.created_at, question.id), question.reading_language
        )
    ):
        if (
            previous.id == question.id
            or previous.created_at > question.created_at
            or previous.reading_language != question.reading_language
        ):
            continue
        answer = ctx.store.qa.answer(previous.id)
        if (
            answer is None
            or answer.paper_id != question.paper_id
            or answer.created_at > question.created_at
            or not answer.statements
        ):
            continue
        text, question_cut = _excerpt(previous.text, 100)
        response, answer_cut = _excerpt("\n".join(s.text for s in answer.statements), 240)
        turns.append(
            {
                "question_id": previous.id,
                "question": text,
                "answer": response,
                "truncated": question_cut or answer_cut,
            }
        )
        if len(turns) == _HISTORY_LIMIT:
            break
    return turns


def _history(builder: _Builder, turns: list[dict[str, Any]]) -> None:
    builder.budget = TOKEN_BUDGET
    for turn in turns:
        candidate = [turn, *builder.history]
        history = {"purpose": _HISTORY_PURPOSE, "turns": candidate}
        if qa_token_count(json.dumps(history, ensure_ascii=False)) > _HISTORY_TOKEN_BUDGET:
            break
        previous = builder.history
        builder.history = candidate
        if not builder.fits(builder.sources, builder.relations, builder.backgrounds):
            builder.history = previous
            break


def prepare(
    ctx: AppContext, question: Question, images: tuple[LLMImage, ...] = ()
) -> dict[str, Any]:
    basis = StaleInputs(ctx, ctx.store.stale_snapshot())
    if question.paper_id is not None and question.paper_id not in basis.papers:
        raise NotFound(f"论文不存在：{question.paper_id}")
    document = _question_document(basis, question)
    route = ctx.llm.require_route("ask")
    system = route.prompt.render({"output_language": language_name(question.reading_language)})
    turns = _history_turns(ctx, question)
    builder = _Builder(
        question,
        basis,
        system,
        research_profile(basis),
        budget=TOKEN_BUDGET - _HISTORY_TOKEN_BUDGET if turns else TOKEN_BUDGET,
    )
    if not builder.fits([], [], {}):
        raise InvalidRequest("问答输入过长，请缩小问题或系统提示后重新提问")
    _canvas(builder)
    reserved = _reserved(builder)
    found = collect(ctx, question, basis, reserved) if reserved else collect(ctx, question, basis)
    if question.paper_id is not None:
        _main(builder, found)
    _memory(builder, found)
    _history(builder, turns)
    data = builder.data(builder.sources, builder.relations, builder.backgrounds)
    text = clean_untrusted(json.dumps(data, ensure_ascii=False, sort_keys=True))
    manifest = _manifest(builder, document, route.prompt.version, text, found)
    if images:
        manifest["images"] = [asdict(image) for image in images]
    return manifest


def _reserved(builder: _Builder) -> tuple[str, ...]:
    return (
        tuple(source.text for source in builder.sources)
        + tuple(row["text"] for row in builder.canvas_notes)
        + tuple(row["quote"] for row in builder.canvas_excerpts)
    )


def _manifest(
    builder: _Builder, document: Any, prompt: str, text: str, found: QARetrieval
) -> dict[str, Any]:
    question, basis = builder.question, builder.basis
    ctx = basis.ctx
    manifest: dict[str, Any] = {
        "contract": CONTRACT,
        "inputs": text,
        "system": builder.system,
        "producer": producer_version(ctx),
        "prompt": prompt,
        "reading_language": question.reading_language,
        "question_hash": stable_hash(asdict(question)),
        "profile_hash": stable_hash(builder.profile),
        "chunker": ctx.settings.chunker.version,
        "document_hash": stable_hash(document.to_dict() if document is not None else None),
        "doc_key": basis.snapshot.fulltexts[question.paper_id].doc_key
        if question.paper_id is not None
        else None,
        "sources": [asdict(source) for source in builder.sources],
        "relations": builder.relations,
        "backgrounds": builder.backgrounds,
        "papers": builder.data(builder.sources, builder.relations, builder.backgrounds)["papers"],
        "paper_metadata": builder.paper_metadata,
        "warnings": list(found.warnings),
    }
    if builder.canvas is not None:
        manifest["canvas"] = builder.canvas
        manifest["canvas_notes"] = builder.canvas_notes
        manifest["canvas_excerpts"] = builder.canvas_excerpts
    return manifest


def _question_document(basis: StaleInputs, question: Question) -> Any:
    if question.paper_id is None:
        return None
    try:
        document = basis.document(question.paper_id)
    except ValueError as error:
        raise InvalidRequest("这篇论文还没有可读取的解析正文，无法问答") from error
    validate_selection(document, question.selection, question.page)
    return document
