import hashlib
from dataclasses import replace
from typing import Any, Literal

from ulid import ULID

from litgleaner.application.activity import current_job_key
from litgleaner.application.context import AppContext
from litgleaner.application.guide_input import document
from litgleaner.application.qa_context import page_text
from litgleaner.domain.document import NormalizedDocument
from litgleaner.domain.errors import InvalidRequest, NotFound, PermanentError
from litgleaner.domain.evidence import verify_quote
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.principle import PrincipleResult, PrincipleStoryboard
from litgleaner.ports.images import GeneratedImage, ImageGenerator, InvalidImageResponse
from litgleaner.ports.llm import LLMCall
from litgleaner.ports.store import Artifact

TASK = "principle"
PrincipleMode = Literal["code", "image_gif"]
MAX_INPUT_CHARS = 24_000
MAX_STEPS = 6
_IMAGE_PROMPT_VERSION = "image-frame"


def enabled(ctx: AppContext) -> bool:
    return ctx.local_settings.principle_enabled() if ctx.local_settings else False


def plan_hash(ctx: AppContext, paper_id: str) -> str:
    return document_fingerprint(ctx, document(ctx, paper_id))


def document_fingerprint(ctx: AppContext, doc: NormalizedDocument) -> str:
    route = ctx.llm.routes.get(TASK)
    return stable_hash(
        {
            "contract": 2,
            "document": doc.to_dict(),
            "language": ctx.settings.reading_language,
            "producer": (route.model, route.prompt.version, route.provider_version)
            if route
            else None,
        }
    )


def _cached(result: PrincipleResult | None) -> dict[str, Any] | None:
    if result is None:
        return None
    data = result.model_dump(mode="json")
    for step in data["steps"]:
        step.pop("image_prompt", None)
        if not step["verified"]:
            step["quote"], step["page"] = "", None
    return data


def _gif_key(paper_id: str, fingerprint: str) -> str:
    return f"principle/{paper_id}/{fingerprint}.gif"


def available_result(
    ctx: AppContext, paper_id: str, fingerprint: str, mode: PrincipleMode
) -> PrincipleResult | None:
    result = ctx.store.principles.get(paper_id, fingerprint, mode)
    if (
        result is not None
        and mode == "image_gif"
        and not ctx.blobs.exists(_gif_key(paper_id, fingerprint))
    ):
        return None
    return result


def view(ctx: AppContext, paper_id: str) -> dict[str, Any]:
    fingerprint = plan_hash(ctx, paper_id)
    code = ctx.store.principles.get(paper_id, fingerprint, "code")
    gif = available_result(ctx, paper_id, fingerprint, "image_gif")
    frame_price = ctx.images.frame_cost_usd if ctx.images is not None else None
    return {
        "enabled": enabled(ctx),
        "configured": TASK in ctx.llm.routes,
        "plan_hash": fingerprint,
        "estimated_cost_usd": ctx.store.runs.average_llm_cost(
            TASK, exclude_prompt_version=_IMAGE_PROMPT_VERSION
        ),
        "estimated_image_cost_usd": (
            frame_price * (len(code.steps) if code else MAX_STEPS)
            if frame_price is not None
            else None
        ),
        "cached": _cached(gif or code),
        "results": {"code": _cached(code), "image_gif": _cached(gif)},
    }


def render_input(doc: NormalizedDocument) -> str:
    remaining = MAX_INPUT_CHARS
    parts: list[str] = []
    for block in doc.blocks:
        prefix = f"[page {block.page}] "
        if remaining <= len(prefix):
            break
        text = block.text[: remaining - len(prefix) - 1]
        parts.append(f"{prefix}{text}\n")
        remaining -= len(parts[-1])
        if len(text) < len(block.text):
            break
    return "".join(parts).rstrip()


def _storyboard(ctx: AppContext, paper_id: str) -> PrincipleStoryboard:
    doc = document(ctx, paper_id)
    result = ctx.llm.call(
        "principle",
        {"reading_language": ctx.settings.reading_language},
        render_input(doc),
        PrincipleStoryboard.model_json_schema(),
        paper_id=paper_id,
    )
    story = PrincipleStoryboard.model_validate(result.data)
    if [step.step_index for step in story.steps] != list(range(1, len(story.steps) + 1)):
        raise InvalidRequest("原理步骤必须连续编号")
    steps = tuple(
        step.model_copy(update={"verified": _verified(doc, step.quote, step.page)})
        for step in story.steps
    )
    return story.model_copy(update={"steps": steps})


def _verified(doc: NormalizedDocument, quote: str, page: int | None) -> bool:
    return bool(quote.strip()) and page is not None and verify_quote(quote, page_text(doc, page))


def _gif(ctx: AppContext, paper_id: str, story: PrincipleStoryboard, fingerprint: str) -> str:
    images, price = image_price(ctx)
    if ctx.animation_encoder is None:
        raise InvalidRequest("尚未配置动画编码器")
    ctx.llm.check_budget(TASK, additional_cost=price * len(story.steps))
    frames = tuple(
        _frame(ctx, paper_id, images, price, step.image_prompt or step.caption)
        for step in story.steps
    )
    try:
        content = ctx.animation_encoder.encode(frames)
    except ValueError:
        raise PermanentError("图像生成结果无法编码为动画") from None
    digest = hashlib.sha256(content).hexdigest()
    key = _gif_key(paper_id, fingerprint)
    ctx.blobs.put(key, content)
    state = ctx.store.papers.get_fulltext(paper_id)
    ctx.store.papers.add_artifact(
        Artifact(
            digest,
            "principle_gif",
            key,
            len(content),
            "principle",
            state.license_basis if state else None,
        ),
        ctx.now_iso(),
    )
    return f"/api/papers/{paper_id}/principle/gif"


def image_price(ctx: AppContext) -> tuple[ImageGenerator, float]:
    images = ctx.images
    if images is None or ctx.animation_encoder is None:
        raise InvalidRequest("尚未配置图像生成器")
    if images.frame_cost_usd is None:
        raise InvalidRequest("请先配置图像生成器的每帧费用")
    return images, images.frame_cost_usd


def _frame(
    ctx: AppContext, paper_id: str, images: ImageGenerator, price: float, prompt: str
) -> GeneratedImage:
    ctx.llm.check_budget(TASK, additional_cost=price)
    call = LLMCall(
        TASK,
        images.model,
        _IMAGE_PROMPT_VERSION,
        0,
        0,
        price,
        False,
        paper_id,
        current_job_key.get(),
    )
    try:
        frame = images.generate_frame(prompt)
    except InvalidImageResponse:
        ctx.store.runs.record_llm_call(call, ctx.now_iso())
        raise
    ctx.store.runs.record_llm_call(replace(call, ok=True), ctx.now_iso())
    return frame


def generate(ctx: AppContext, paper_id: str, fingerprint: str, mode: PrincipleMode) -> None:
    if available_result(ctx, paper_id, fingerprint, mode) is not None:
        return
    story = ctx.store.principles.get(paper_id, fingerprint, "code")
    if story is None:
        story = _save(ctx, paper_id, fingerprint, _storyboard(ctx, paper_id), "code")
    if mode == "image_gif":
        _save(ctx, paper_id, fingerprint, story, mode, url=_gif(ctx, paper_id, story, fingerprint))


def _save(
    ctx: AppContext,
    paper_id: str,
    fingerprint: str,
    story: PrincipleStoryboard,
    mode: PrincipleMode,
    *,
    url: str | None = None,
) -> PrincipleResult:
    result = PrincipleResult(
        title=story.title,
        summary=story.summary,
        steps=story.steps,
        id=str(ULID()),
        mode=mode,
        gif_url=url,
    )
    return ctx.store.principles.add(
        paper_id, fingerprint, result, ctx.settings.reading_language, ctx.now_iso()
    )


def gif_content(ctx: AppContext, paper_id: str) -> bytes:
    fingerprint = plan_hash(ctx, paper_id)
    if ctx.store.principles.get(paper_id, fingerprint, "image_gif") is None:
        raise NotFound("暂无原理动画")
    key = _gif_key(paper_id, fingerprint)
    if not ctx.blobs.exists(key):
        raise NotFound("原理动画已清理")
    return ctx.blobs.get(key)
