import json
from dataclasses import asdict
from difflib import unified_diff
from typing import Annotated

import typer

from litgleaner import cli_shared
from litgleaner.application import topic_draft
from litgleaner.application.context import AppContext
from litgleaner.application.job_runner import run_stage
from litgleaner.application.stages.topic_draft import TopicDraftStage
from litgleaner.domain.errors import LitGleanerError
from litgleaner.domain.topic_draft import TopicDraft


def _diff(ctx: AppContext, topic_id: str, draft: TopicDraft) -> None:
    current = topic_draft.view(ctx, topic_id)
    before = {
        "include": current.current.include,
        "synonyms": dict(current.current.synonyms),
        "exclude": current.current.exclude,
        "anchors": current.current.anchors,
        "glossary": [term.model_dump() for term in current.glossary],
    }
    after = {
        "include": tuple(term.term for term in draft.include),
        "synonyms": {term.term: term.synonyms for term in draft.include if term.synonyms},
        "exclude": tuple(term.term for term in draft.exclude),
        "anchors": tuple(term.term for term in draft.include if term.anchor),
        "glossary": [term.model_dump() for term in draft.glossary],
    }
    old = json.dumps(before, ensure_ascii=False, indent=2).splitlines()
    new = json.dumps(after, ensure_ascii=False, indent=2).splitlines()
    typer.echo(
        "\n".join(
            unified_diff(
                old, new, fromfile="当前检索式/术语表", tofile="草稿检索式/术语表", lineterm=""
            )
        )
        or "检索式/术语表无变化"
    )


def _execute(ctx: AppContext, topic_id: str, plan_hash: str) -> TopicDraft:
    queued = topic_draft.queue(ctx, topic_id, plan_hash)
    if queued.status != "done":
        run_stage(ctx, TopicDraftStage(), specs=(), allowed_keys=frozenset({queued.job_key}))
    result = topic_draft.status(ctx, topic_id, queued.job_key)
    if result.status != "done" or result.draft is None:
        typer.echo(result.last_error or "草稿尚未完成，请检查模型配置或稍后重试", err=True)
        raise typer.Exit(1)
    return result.draft


def draft_command(
    topic_id: str,
    preview_only: Annotated[bool, typer.Option("--preview", help="仅预览种子和费用")] = False,
    execute: Annotated[bool, typer.Option("--execute", help="确认执行起草")] = False,
    plan: Annotated[str | None, typer.Option("--plan", help="已预览的计划指纹")] = None,
    config: cli_shared.ConfigOption = cli_shared.DEFAULT_CONFIG,
) -> None:
    """预览种子与费用，运行 draft 阶段并展示差异；不改当前检索式。"""
    try:
        ctx = cli_shared.context_or_exit(config)
        preview = topic_draft.preview(ctx, topic_id)
        typer.echo(
            json.dumps(asdict(preview), ensure_ascii=False, default=lambda v: v.model_dump())
        )
        cli_shared.anchor_summary(ctx, topic_id)
        typer.echo(
            "候选期刊："
            + json.dumps([asdict(v) for v in preview.suggested_venues], ensure_ascii=False)
        )
        if preview_only:
            return
        if not execute and "draft" not in ctx.llm.routes and not preview.cached:
            typer.echo("尚未配置 draft 模型，本次仅预览")
            return
        with cli_shared.run_lock(cli_shared.load_or_exit(config)):
            draft = _execute(ctx, topic_id, plan or preview.plan_hash)
        typer.echo(f"草稿已保存：{topic_id}.draft.yaml")
        _diff(ctx, topic_id, draft)
    except LitGleanerError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
