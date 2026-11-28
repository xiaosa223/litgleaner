"""命令行共用的参数、错误显示、加载和运行锁。"""

import os
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from functools import wraps
from pathlib import Path
from typing import Annotated

import typer

from litgleaner.adapters.llm.acp_presets import PRESETS, executable, process_environment
from litgleaner.adapters.secrets import SystemSecretStore
from litgleaner.application import acquire_ops, venue_sync
from litgleaner.application.context import AppContext
from litgleaner.bootstrap import CONTACT_EMAIL, build_context, zotero_status
from litgleaner.domain.errors import ConfigError, InvalidRequest, LitGleanerError, NotFound
from litgleaner.domain.survey import SurveyPreview
from litgleaner.infra.config import LoadedConfig, load_config
from litgleaner.infra.config_seed import seed_config
from litgleaner.infra.data_dir_settings import resolve_configured_data_dir
from litgleaner.infra.db.backup import SnapshotCheck, apply_snapshot, upgrade_with_backup
from litgleaner.infra.db.migrate import is_up_to_date
from litgleaner.infra.run_lock import try_all_run_locks
from litgleaner.infra.run_lock import try_run_lock as _try_run_lock

ConfigOption = Annotated[
    Path, typer.Option("--config", envvar="LITGLEANER_CONFIG", help="配置目录")
]
BundleOption = Annotated[
    Path | None, typer.Option("--bundle", envvar="LITGLEANER_BUNDLE", help="安装包只读资源目录")
]
DEFAULT_CONFIG = Path("config")
SinceOption = Annotated[
    datetime | None, typer.Option(formats=["%Y-%m-%d"], help="只处理此日期之后的论文")
]
venues_app = typer.Typer(help="期刊开放指标", no_args_is_help=True)
acquire_app = typer.Typer(help="获取原文", no_args_is_help=True)


def friendly[**P, R](command: Callable[P, R]) -> Callable[P, R]:
    """用户输入或配置错误只显示说明，不显示堆栈。真正的程序错误仍然会暴露。"""

    @wraps(command)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return command(*args, **kwargs)
        except ConfigError as error:
            typer.secho(str(error), fg=typer.colors.RED, err=True)
            raise typer.Exit(2) from error

    return wrapper


def echo(message: str) -> None:
    typer.echo(message)


def load_or_exit(path: Path, *, bundle_dir: Path | None = None) -> LoadedConfig:
    try:
        if path == DEFAULT_CONFIG and (configured := resolve_configured_data_dir()) is not None:
            path = configured / "config"
        if bundle_dir is not None:
            seed_config(bundle_dir, path)
        return load_config(path, bundle_dir=bundle_dir)
    except (ConfigError, InvalidRequest) as error:
        typer.secho(str(error), fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from error


def context_or_exit(
    path: Path, *, allow_missing_llm_keys: bool = False, bundle_dir: Path | None = None
) -> AppContext:
    config = load_or_exit(path, bundle_dir=bundle_dir)
    if not is_up_to_date(config.database_url):
        typer.secho("数据库不是最新版本，请先执行：litgleaner db upgrade", fg="red", err=True)
        raise typer.Exit(2)
    try:
        return build_context(config, allow_missing_llm_keys=allow_missing_llm_keys)
    except ConfigError as error:
        typer.secho(str(error), fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from error


def serve_context_or_exit(
    path: Path, *, bundle_dir: Path | None = None
) -> tuple[LoadedConfig, AppContext]:
    config = load_or_exit(path, bundle_dir=bundle_dir)
    if not is_up_to_date(config.database_url):
        with run_lock(config):
            try:
                upgrade_with_backup(
                    config.database_path,
                    config.backup_dir,
                    keep=config.app.backup.keep,
                    now=datetime.now(UTC),
                )
            except LitGleanerError as error:
                typer.secho(str(error), fg="red", err=True)
                raise typer.Exit(1) from error
    return config, context_or_exit(path, allow_missing_llm_keys=True, bundle_dir=bundle_dir)


@contextmanager
def run_lock(config: LoadedConfig) -> Iterator[None]:
    """定时任务可能重叠。同一时间只允许一个流程运行，避免重复调用和重复计费。"""
    with try_all_run_locks(config) as acquired:
        if not acquired:
            typer.secho("已有流程正在运行，本次退出", fg="yellow", err=True)
            raise typer.Exit(3)
        yield


def restore_apply(snapshot: Path, config: Path) -> SnapshotCheck:
    loaded = load_or_exit(config)
    with try_all_run_locks(loaded) as acquired:
        if not acquired:
            typer.secho("已有服务或流程正在运行，不能恢复数据库", fg="red", err=True)
            raise typer.Exit(1)
        try:
            return apply_snapshot(
                snapshot,
                loaded.database_path,
                loaded.backup_dir,
                keep=loaded.app.backup.keep,
                now=datetime.now(UTC),
            )
        except LitGleanerError as error:
            typer.secho(str(error), fg="red", err=True)
            raise typer.Exit(1) from error


@contextmanager
def try_run_lock(config: LoadedConfig) -> Iterator[bool]:
    with _try_run_lock(config) as acquired:
        yield acquired


# doctor 用的配置检查
_FAKE_PREFIX = "fake_"


def enabled_adapters(config: LoadedConfig) -> list[tuple[str, tuple[str, ...]]]:
    groups = [
        *config.sources.values(),
        *config.channels.values(),
        *config.llm.providers.values(),
        *config.app.fulltext,
        config.app.parser,
    ]
    return [(item.adapter, item.credentials_env) for item in groups if item.enabled]


def missing_optional(config: LoadedConfig) -> list[str]:
    groups = [*config.sources.values(), *config.app.fulltext]
    secrets = SystemSecretStore()
    missing = sorted(
        name
        for name in {name for item in groups if item.enabled for name in item.optional_env}
        if not secrets.get(name)
    )
    real = [i for i in groups if i.enabled and not i.adapter.startswith(_FAKE_PREFIX)]
    if real and not os.environ.get(CONTACT_EMAIL):
        missing.append(CONTACT_EMAIL)
    if not missing:
        return []
    return [f"可选环境变量未设置：{', '.join(missing)}。不影响运行，但部分来源额度更低或会跳过"]


def acp_warnings(config: LoadedConfig) -> list[str]:
    env = process_environment("codex")
    commands = {command for command, _args in PRESETS.values()}
    for provider in config.llm.providers.values():
        if provider.adapter == "acp" and provider.enabled:
            command = provider.options.get("command")
            if isinstance(command, str):
                commands.add(command)
    return [
        f"可选 ACP 程序尚未安装：{command}（仅影响对应的本机问答）"
        for command in sorted(commands)
        if executable(command, env) is None
    ]


def missing_credentials(config: LoadedConfig) -> list[str]:
    secrets = SystemSecretStore()
    return [
        f"{adapter} 需要密钥 {name}"
        for adapter, names in enabled_adapters(config)
        for name in names
        if not secrets.get(name)
    ]


def fake_adapters(config: LoadedConfig) -> list[str]:
    fakes = sorted({name for name, _ in enabled_adapters(config) if name.startswith(_FAKE_PREFIX)})
    return [f"正在使用演示用的假适配器：{', '.join(fakes)}，结果不是真实数据"] if fakes else []


def runtime_warnings(ctx: AppContext) -> list[str]:
    warnings: list[str] = []
    states = ctx.store.judgments.topic_states()
    if not any(state.status == "active" for state in states):
        warnings.append("没有启用中的主题，请执行 litgleaner topic activate <id>")
    dead = ctx.store.jobs.list_by_status("dead")
    if dead:
        warnings.append(f"有 {len(dead)} 个死信任务，用 litgleaner jobs list 查看")
    return warnings


def library_warnings(config: LoadedConfig) -> list[str]:
    library = config.app.library
    if library is None or not library.enabled or library.adapter != "zotero_local":
        return []
    try:
        lines = zotero_status(config)
    except LitGleanerError as error:
        return [f"Zotero 暂时写不进去（选中的论文会排队等待）：{error}"]
    return [line for line in lines if line.startswith("未授权")]


@acquire_app.command("retry")
def acquire_retry(
    topic: Annotated[str | None, typer.Option("--topic", help="只处理指定主题")] = None,
    execute: Annotated[bool, typer.Option("--execute", help="确认将论文加入队列")] = False,
    config: ConfigOption = DEFAULT_CONFIG,
) -> None:
    """预览或排队重抓缺失的 PDF。"""
    ctx = context_or_exit(config, allow_missing_llm_keys=True)
    try:
        if execute:
            echo(f"已加入重抓队列：{acquire_ops.retry_missing(ctx, topic)} 篇")
        else:
            echo(f"可重抓缺失原文：{len(acquire_ops.preview_missing(ctx, topic))} 篇")
            echo("确认排队时加 --execute")
    except NotFound as error:
        raise typer.BadParameter(str(error), param_hint="--topic") from error


def anchor_summary(ctx: AppContext, topic_id: str) -> None:
    topic = ctx.topics[topic_id]
    echo(f"锚点词：{'、'.join(topic.query.anchors) or '无'}")
    echo(f"锚点论文：{'、'.join(topic.seeds.anchor_dois) or '无'}")


def survey_matches(ctx: AppContext, result: SurveyPreview) -> None:
    anchor_summary(ctx, result.topic_id)
    counts = Counter(item.match.kind for item in result.candidates if item.match is not None)
    echo(
        f"候选命中方式：锚点词 {counts['anchor']}，"
        f"引用锚点论文 {counts['cites_anchor']}，包含词 {counts['term']}"
    )


@venues_app.command("sync")
def venues_sync(config: ConfigOption = DEFAULT_CONFIG) -> None:
    """同步文库与推荐所涉期刊的开放指标；30 天内同步过的跳过，失败的保留旧值。"""
    try:
        summary = venue_sync.sync(context_or_exit(config))
    except LitGleanerError as error:
        typer.secho(str(error), fg=typer.colors.RED, err=True)
        raise typer.Exit(1) from error
    echo(f"查询 {summary.requested}，跳过 {summary.skipped}，更新 {summary.updated}")
    for message in summary.errors:
        typer.secho(f"失败：{message}", fg=typer.colors.YELLOW)
    if summary.failed:
        echo(f"未更新的 ISSN：{'、'.join(summary.failed)}")
