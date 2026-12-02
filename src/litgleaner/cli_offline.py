"""Command-line entry points for offline maintenance and read-only tools."""

import json
import sys
from contextlib import closing
from datetime import UTC, datetime
from typing import Annotated, Literal

import typer

from litgleaner.application import audit, public_review
from litgleaner.application.library import sync_saved
from litgleaner.bootstrap_args import build_blobstore
from litgleaner.cli_shared import (
    DEFAULT_CONFIG,
    ConfigOption,
    SinceOption,
    context_or_exit,
    friendly,
)
from litgleaner.domain.errors import ConfigError, InvalidRequest, LitGleanerError
from litgleaner.domain.identity import MergeDecision, PaperMergeCandidate
from litgleaner.infra.config import load_read_settings
from litgleaner.infra.db.calibration_repo import calibrate
from litgleaner.infra.db.mcp_read import McpReadTools
from litgleaner.infra.storage_admin import open_current_store, run_gc, storage_stats
from litgleaner.mcp_server import serve_stdio
from litgleaner.source_replay import replay_sources

DryRunOption = Annotated[bool, typer.Option("--dry-run/--execute")]
merge_app = typer.Typer(help="审核论文合并候选", no_args_is_help=True)
audit_app = typer.Typer(help="覆盖率和漏检诊断", no_args_is_help=True)
public_review_app = typer.Typer(help="公开发布人工审核", no_args_is_help=True)
TopicOption = Annotated[str, typer.Option("--topic")]


@friendly
def library_sync(config: ConfigOption = DEFAULT_CONFIG) -> None:
    ctx = context_or_exit(config, allow_missing_llm_keys=True)
    typer.echo(f"read\t{sync_saved(ctx)}")


@audit_app.command("coverage")
@friendly
def audit_coverage(topic: TopicOption, config: ConfigOption = DEFAULT_CONFIG) -> None:
    ctx = context_or_exit(config, allow_missing_llm_keys=True)
    typer.echo(json.dumps(audit.audit_coverage(ctx, topic), ensure_ascii=False))


@audit_app.command("gate-drops")
@friendly
def audit_gate_drops(topic: TopicOption, config: ConfigOption = DEFAULT_CONFIG) -> None:
    ctx = context_or_exit(config, allow_missing_llm_keys=True)
    typer.echo(json.dumps(audit.audit_gate_drops(ctx, topic), ensure_ascii=False))


@audit_app.command("miss")
@friendly
def audit_miss(identifier: str, topic: TopicOption, config: ConfigOption = DEFAULT_CONFIG) -> None:
    ctx = context_or_exit(config, allow_missing_llm_keys=True)
    typer.echo(json.dumps(audit.audit_miss(ctx, topic, identifier), ensure_ascii=False))


@public_review_app.command("list")
@friendly
def public_reviews(status: str = "pending", config: ConfigOption = DEFAULT_CONFIG) -> None:
    ctx = context_or_exit(config, allow_missing_llm_keys=True)
    typer.echo(json.dumps(public_review.list_reviews(ctx, status), ensure_ascii=False))


@public_review_app.command("approve")
@friendly
def approve_public(review_id: str, config: ConfigOption = DEFAULT_CONFIG) -> None:
    ctx = context_or_exit(config, allow_missing_llm_keys=True)
    typer.echo(json.dumps(public_review.decide(ctx, review_id, True), ensure_ascii=False))


@public_review_app.command("reject")
@friendly
def reject_public(review_id: str, config: ConfigOption = DEFAULT_CONFIG) -> None:
    ctx = context_or_exit(config, allow_missing_llm_keys=True)
    typer.echo(json.dumps(public_review.decide(ctx, review_id, False), ensure_ascii=False))


def mcp(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """通过标准输入输出提供只读 MCP 工具。"""
    try:
        loaded = load_read_settings(config)
    except ConfigError as error:
        typer.echo("无法加载 MCP 配置", err=True)
        raise typer.Exit(2) from error
    serve_stdio(sys.stdin, sys.stdout, McpReadTools(loaded))


@friendly
def rubric_eval(
    topic_id: str,
    json_output: Annotated[bool, typer.Option("--json")] = False,
    config: ConfigOption = DEFAULT_CONFIG,
) -> None:
    """用现有评估、初筛、种子和反馈离线校准指标。"""
    loaded = load_read_settings(config)
    with open_current_store(loaded, read_only=True):
        result = calibrate(loaded, topic_id)
    if json_output:
        typer.echo(json.dumps(result, ensure_ascii=False))
    else:
        for key, value in result.items():
            typer.echo(f"{key}\t{json.dumps(value, ensure_ascii=False)}")


@friendly
def stats(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """查看各类数据量、存储大小和信号源贡献。"""
    loaded = load_read_settings(config)
    try:
        with closing(build_blobstore(loaded)) as blobs:
            counts = storage_stats(loaded, blobs)
    except ConfigError:
        raise
    except LitGleanerError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    source_lines = [key for key in sorted(counts) if key.startswith("source:")]
    lines = [*sorted(counts.keys() - {*source_lines, "llm_calls"}), *source_lines, "llm_calls"]
    for key in lines:
        typer.echo(f"{key}\t{counts[key]}")


@friendly
def gc(dry_run: DryRunOption = True, config: ConfigOption = DEFAULT_CONFIG) -> None:
    """预览或清理超过保留期限的存储对象。"""
    try:
        loaded = load_read_settings(config)
        with closing(build_blobstore(loaded)) as blobs:
            report = run_gc(loaded, blobs, dry_run=dry_run)
    except ConfigError:
        raise
    except LitGleanerError as error:
        typer.echo(str(error), err=True)
        raise typer.Exit(1) from error
    typer.echo(f"mode\t{'dry-run' if dry_run else 'execute'}")
    typer.echo(f"candidate_count\t{len(report.candidates)}")
    typer.echo(f"candidate_bytes\t{report.candidate_bytes}")
    typer.echo(f"deleted_count\t{len(report.deleted)}")
    typer.echo(f"deleted_bytes\t{report.deleted_bytes}")
    for key, reason in report.failures:
        typer.echo(f"{key}\t{reason}", err=True)
    if report.failures:
        raise typer.Exit(1)


@friendly
def replay(
    source: str,
    since: SinceOption = None,
    dry_run: DryRunOption = True,
    config: ConfigOption = DEFAULT_CONFIG,
) -> None:
    """从配置的存储读取录制内容，离线解析并重放来源。"""
    loaded = load_read_settings(config)
    with (
        open_current_store(loaded, read_only=dry_run) as store,
        closing(build_blobstore(loaded)) as blobs,
    ):
        try:
            report = replay_sources(
                store, blobs, source, since.date().isoformat() if since else None, dry_run=dry_run
            )
        except ValueError as error:
            typer.echo(str(error), err=True)
            raise typer.Exit(1) from error
    typer.echo(f"mode\t{'dry-run' if dry_run else 'execute'}")
    typer.echo(f"attempt_count\t{len(report.outcomes)}")
    for outcome in report.outcomes:
        line = f"{outcome.attempt_id}\t{outcome.status}"
        typer.echo(f"{line}\t{outcome.reason or ''}", err=outcome.status == "failed")
    if any(outcome.status == "failed" for outcome in report.outcomes):
        raise typer.Exit(1)


def _merge_line(candidate: PaperMergeCandidate) -> str:
    return (
        f"{candidate.id}\t{candidate.status}\t{candidate.source_paper_id}\t"
        f"{candidate.target_paper_id}\t{candidate.score:.3f}\t{candidate.reason}"
    )


@merge_app.command("list")
@friendly
def list_merges(
    all_statuses: Annotated[bool, typer.Option("--all")] = False,
    config: ConfigOption = DEFAULT_CONFIG,
) -> None:
    """列出待处理的合并候选。"""
    with open_current_store(load_read_settings(config), read_only=True) as store:
        candidates = store.papers.list_merge_candidates(status=None if all_statuses else "pending")
    for candidate in candidates:
        typer.echo(_merge_line(candidate))


def _decide_merge(
    config: ConfigOption, candidate_id: str, decision: MergeDecision | Literal["undone"]
) -> None:
    with open_current_store(load_read_settings(config), read_only=False) as store:
        try:
            now = datetime.now(UTC).isoformat()
            candidate = (
                store.papers.undo_merge_candidate(candidate_id, now)
                if decision == "undone"
                else store.papers.decide_merge_candidate(candidate_id, decision, now)
            )
            if candidate is None:
                raise InvalidRequest("未找到论文合并候选")
        except InvalidRequest as error:
            typer.echo(str(error), err=True)
            raise typer.Exit(1) from error
    typer.echo(_merge_line(candidate))


@merge_app.command("accept")
@friendly
def accept_merge(candidate_id: str, config: ConfigOption = DEFAULT_CONFIG) -> None:
    """将来源论文并入目标论文。"""
    _decide_merge(config, candidate_id, "accepted")


@merge_app.command("reject")
@friendly
def reject_merge(candidate_id: str, config: ConfigOption = DEFAULT_CONFIG) -> None:
    """拒绝合并候选。"""
    _decide_merge(config, candidate_id, "rejected")


@merge_app.command("undo")
@friendly
def undo_merge(candidate_id: str, config: ConfigOption = DEFAULT_CONFIG) -> None:
    """撤销已接受的合并。"""
    _decide_merge(config, candidate_id, "undone")
