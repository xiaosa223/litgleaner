"""命令行共用的参数、错误显示、加载和运行锁。"""

import errno
import json
import os
import sys
from collections import Counter
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import asdict
from functools import wraps
from pathlib import Path
from typing import Annotated, BinaryIO

import typer

from litgleaner.adapters.secrets import SystemSecretStore
from litgleaner.application import topic_draft
from litgleaner.application.context import AppContext
from litgleaner.bootstrap import CONTACT_EMAIL, build_context
from litgleaner.domain.errors import ConfigError
from litgleaner.domain.survey import SurveyPreview
from litgleaner.infra.config import LoadedConfig, load_config
from litgleaner.infra.db.migrate import is_up_to_date

if sys.platform == "win32":
    import msvcrt
else:
    import fcntl

ConfigOption = Annotated[
    Path, typer.Option("--config", envvar="LITGLEANER_CONFIG", help="配置目录")
]
DEFAULT_CONFIG = Path("config")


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


def load_or_exit(path: Path) -> LoadedConfig:
    try:
        return load_config(path)
    except ConfigError as error:
        typer.secho(str(error), fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from error


def context_or_exit(path: Path) -> AppContext:
    config = load_or_exit(path)
    if not is_up_to_date(config.database_url):
        typer.secho("数据库不是最新版本，请先执行：litgleaner db upgrade", fg="red", err=True)
        raise typer.Exit(2)
    try:
        return build_context(config)
    except ConfigError as error:
        typer.secho(str(error), fg=typer.colors.RED, err=True)
        raise typer.Exit(2) from error


def _try_lock(handle: BinaryIO) -> bool:
    """锁定固定文件的首字节；只把系统明确报告的锁竞争视作占用。"""
    handle.seek(0, os.SEEK_END)
    if handle.tell() == 0:
        handle.write(b"\0")
        handle.flush()
    handle.seek(0)
    try:
        if sys.platform == "win32":
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as error:
        if error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            return False
        raise
    return True


@contextmanager
def run_lock(config: LoadedConfig) -> Iterator[None]:
    """定时任务可能重叠。同一时间只允许一个流程运行，避免重复调用和重复计费。"""
    path = config.path(config.app.database).with_suffix(".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        if not _try_lock(handle):
            typer.secho("已有流程正在运行，本次退出", fg="yellow", err=True)
            raise typer.Exit(3)
        yield


@contextmanager
def try_run_lock(config: LoadedConfig) -> Iterator[bool]:
    """和 run_lock 是同一把锁，但拿不到时不退出，返回 False 由调用方决定稍后再试。"""
    path = config.path(config.app.database).with_suffix(".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as handle:
        yield _try_lock(handle)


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


@friendly
def topic_draft_command(
    topic_id: str,
    execute: Annotated[bool, typer.Option("--execute", help="确认起草计划")] = False,
    plan: Annotated[str | None, typer.Option("--plan", help="已预览的计划指纹")] = None,
    config: ConfigOption = DEFAULT_CONFIG,
) -> None:
    """预览起草费用，确认后排队生成检索式草稿。"""
    ctx = context_or_exit(config)
    if execute:
        if plan is None:
            raise typer.BadParameter("--execute 需要 --plan")
        with run_lock(load_or_exit(config)):
            result = topic_draft.queue(ctx, topic_id, plan)
        echo(json.dumps(asdict(result), ensure_ascii=False, default=lambda v: v.model_dump()))
        return
    if plan is not None:
        raise typer.BadParameter("--plan 需与 --execute 一起使用")
    preview = topic_draft.preview(ctx, topic_id)
    echo(json.dumps(asdict(preview), ensure_ascii=False, default=lambda v: v.model_dump()))
    anchor_summary(ctx, topic_id)
    saved = topic_draft.view(ctx, topic_id).draft
    if saved is not None:
        echo(f"草稿锚点词：{'、'.join(item.term for item in saved.include if item.anchor) or '无'}")
        echo(f"草稿锚点论文：{'、'.join(item.title for item in saved.anchor_works) or '无'}")
    echo(f"确认起草：topic draft {topic_id} --execute --plan {preview.plan_hash}")
