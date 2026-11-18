"""只执行已确认的冻结问答，调用前后核验同一组来源并保存一次答案。"""

from collections.abc import Mapping
from time import monotonic
from typing import Any

from ulid import ULID

from litgleaner.application.context import AppContext
from litgleaner.application.llm_gateway import LLMResult
from litgleaner.application.qa_draft import DraftBuffer
from litgleaner.application.qa_memory_evidence import verified_statements
from litgleaner.application.qa_memory_state import check, state_token
from litgleaner.application.qa_schema import ANSWER_SCHEMA
from litgleaner.application.stale_inputs import StaleInputs
from litgleaner.domain.errors import PermanentError
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.language import language_name
from litgleaner.domain.qa import Answer, Question
from litgleaner.ports.llm import LLMImage, TextDelta


def _checked(ctx: AppContext, question: Question, manifest: Mapping[str, Any]) -> StaleInputs:
    basis = StaleInputs(ctx, ctx.store.stale_snapshot())
    reasons, unchecked = check(basis, question, manifest)
    if reasons or unchecked:
        raise PermanentError("；".join((*reasons, *unchecked, "请重新提问")))
    return basis


def process(ctx: AppContext, question: Question, manifest: Mapping[str, Any]) -> None:
    _checked(ctx, question, manifest)
    result = _generate(ctx, question, manifest)
    ctx.qa_live.publish(question.id, "phase", "verifying")
    basis = _checked(ctx, question, manifest)
    answer = Answer(
        str(ULID()),
        question.paper_id,
        question.id,
        verified_statements(question, manifest, basis, result.data["statements"]),
        result.model,
        result.prompt_version,
        stable_hash(manifest["inputs"]),
        ctx.now_iso(),
        dict(manifest),
        str(manifest["producer"]),
    )
    token = state_token(basis, manifest)
    with ctx.store.atomic():
        current = StaleInputs(ctx, ctx.store.stale_snapshot())
        if state_token(current, manifest) != token:
            raise PermanentError("问答使用的论文、关系或笔记已经变化，请重新提问")
        ctx.store.qa.add_answer(answer)


def _generate(ctx: AppContext, question: Question, manifest: Mapping[str, Any]) -> LLMResult:
    ctx.qa_live.publish(question.id, "phase", "sending")
    raw_images = manifest.get("images") or ()
    images = tuple(
        LLMImage(str(item["media_type"]), str(item["data_base64"]))
        for item in raw_images
        if isinstance(item, Mapping) and item.get("media_type") and item.get("data_base64")
    )
    stream = ctx.llm.complete_stream(
        "ask",
        {"output_language": language_name(question.reading_language)},
        manifest["inputs"],
        ANSWER_SCHEMA,
        paper_id=question.paper_id,
        images=images,
    )
    draft = DraftBuffer()
    attempt = 1
    ctx.qa_live.publish(question.id, "phase", "generating")
    for event in stream:
        if stream.attempt != attempt:
            draft = DraftBuffer()
            attempt = stream.attempt
            ctx.qa_live.publish(question.id, "draft", "")
        if isinstance(event, TextDelta) and (snapshot := draft.push(event.text, monotonic())):
            ctx.qa_live.publish(question.id, "draft", snapshot)
    if snapshot := draft.flush():
        ctx.qa_live.publish(question.id, "draft", snapshot)
    if stream.result is None:
        raise PermanentError("问答模型没有返回完整结果，请重新提问")
    return stream.result
