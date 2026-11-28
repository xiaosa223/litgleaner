import hashlib
import threading
from typing import Any, Literal

from ulid import ULID

from litgleaner.application.context import AppContext
from litgleaner.application.guide_input import document
from litgleaner.application.qa_context import page_text
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.domain.evidence import verify_quote
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.principle import PrincipleResult, PrincipleStoryboard
from litgleaner.ports.store import Artifact

_GENERATION_LOCK = threading.Lock()


def enabled(ctx: AppContext) -> bool:
    return ctx.local_settings.principle_enabled() if ctx.local_settings else False


def plan_hash(ctx: AppContext, paper_id: str) -> str:
    doc = document(ctx, paper_id)
    route = ctx.llm.routes.get("principle")
    return stable_hash(
        {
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
    return data


def view(ctx: AppContext, paper_id: str) -> dict[str, Any]:
    fingerprint = plan_hash(ctx, paper_id)
    cached = ctx.store.principles.get(
        paper_id, fingerprint, "image_gif"
    ) or ctx.store.principles.get(paper_id, fingerprint, "code")
    return {
        "enabled": enabled(ctx),
        "plan_hash": fingerprint,
        "estimated_cost_usd": ctx.store.runs.average_llm_cost("principle"),
        "cached": _cached(cached),
    }


def _storyboard(ctx: AppContext, paper_id: str) -> PrincipleStoryboard:
    doc = document(ctx, paper_id)
    result = ctx.llm.call(
        "principle",
        {"reading_language": ctx.settings.reading_language},
        "\n".join(f"[page {block.page}] {block.text}" for block in doc.blocks),
        PrincipleStoryboard.model_json_schema(),
        paper_id=paper_id,
    )
    story = PrincipleStoryboard.model_validate(result.data)
    if [step.step_index for step in story.steps] != list(range(1, len(story.steps) + 1)):
        raise InvalidRequest("原理步骤必须连续编号")
    steps = tuple(
        step.model_copy(
            update={
                "verified": bool(step.quote.strip())
                and verify_quote(
                    step.quote,
                    page_text(doc, step.page)
                    if step.page is not None
                    else "\n".join(block.text for block in doc.blocks),
                )
            }
        )
        for step in story.steps
    )
    return story.model_copy(update={"steps": steps})


def _gif(ctx: AppContext, paper_id: str, story: PrincipleStoryboard, fingerprint: str) -> str:
    if ctx.images is None or ctx.animation_encoder is None:
        raise InvalidRequest("尚未配置图像生成器")
    frames = tuple(
        ctx.images.generate_frame(step.image_prompt or step.caption) for step in story.steps
    )
    content = ctx.animation_encoder.encode(frames)
    digest = hashlib.sha256(content).hexdigest()
    key = f"principle/{paper_id}/{fingerprint}.gif"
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


def generate(
    ctx: AppContext, paper_id: str, fingerprint: str, mode: Literal["code", "image_gif"]
) -> dict[str, Any]:
    if not enabled(ctx):
        raise InvalidRequest("请先启用原理讲解")
    with _GENERATION_LOCK:
        if plan_hash(ctx, paper_id) != fingerprint:
            raise InvalidRequest("原文或模型设置已变化，请重新确认")
        if mode == "image_gif" and (ctx.images is None or ctx.animation_encoder is None):
            raise InvalidRequest("尚未配置图像生成器")
        cached = ctx.store.principles.get(paper_id, fingerprint, mode)
        if cached is None:
            story = ctx.store.principles.get(paper_id, fingerprint, "code") or _storyboard(
                ctx, paper_id
            )
            url = _gif(ctx, paper_id, story, fingerprint) if mode == "image_gif" else None
            cached = PrincipleResult(
                **story.model_dump(include={"title", "summary", "steps"}),
                id=str(ULID()),
                mode=mode,
                gif_url=url,
            )
            cached = ctx.store.principles.add(
                paper_id, fingerprint, cached, ctx.settings.reading_language, ctx.now_iso()
            )
        return {**view(ctx, paper_id), "cached": _cached(cached)}


def gif_content(ctx: AppContext, paper_id: str) -> bytes:
    fingerprint = plan_hash(ctx, paper_id)
    if ctx.store.principles.get(paper_id, fingerprint, "image_gif") is None:
        raise NotFound("暂无原理动画")
    key = f"principle/{paper_id}/{fingerprint}.gif"
    if not ctx.blobs.exists(key):
        raise NotFound("原理动画已清理")
    return ctx.blobs.get(key)
