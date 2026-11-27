"""常驻服务（第 15.5 节）：组合领读器、定时调度和可选的渠道监听。

- 只监听 127.0.0.1，端口默认随机；每次启动生成新的启动令牌。
- 调度和命令行共用同一把运行锁：命令行正在跑流程时，本轮直接跳过，下一轮再试。
- 按配置时区每天备份一次；同日重启复用已完成快照，失败留到后续调度重试。
- 渠道回调只入队，由调度线程持共享锁执行反馈和文献库任务。
"""

import html
import logging
import os
import queue
import socket
import sys
import threading
import webbrowser
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import TextIO

import uvicorn

from litgleaner.adapters.feishu.listener import FeishuListener
from litgleaner.adapters.llm.local_agent import close_local_agents
from litgleaner.adapters.secrets import SystemSecretStore
from litgleaner.application.context import AppContext
from litgleaner.application.inbound import apply_click
from litgleaner.application.institutional_pdf import InstitutionalPdfStage
from litgleaner.application.pipeline import (
    RunReport,
    has_batch_on_demand_work,
    has_due_inbox_facts,
    has_interactive_work,
    prepare_inbox_papers,
    run_batch_on_demand,
    run_interactive,
    run_scheduled_pipeline,
    run_stage,
)
from litgleaner.application.venue_sync import sync_if_due as sync_venues_if_due
from litgleaner.bootstrap import build_feishu_listener
from litgleaner.domain.errors import (
    ConfigError,
)
from litgleaner.infra.config import LoadedConfig
from litgleaner.infra.db.backup import ensure_daily_snapshot
from litgleaner.infra.instance_identity import load_instance_id
from litgleaner.infra.run_lock import try_institutional_pdf_lock, try_interactive_lock, try_run_lock
from litgleaner.ports.inbound import CardClick
from litgleaner.ports.secrets import SecretStore
from litgleaner.server.app import create_app
from litgleaner.server.codex_workspace import CodexWorkspace
from litgleaner.server.security import LocalSecurity
from litgleaner.service_models import ModelRuntime

logger = logging.getLogger(__name__)

DEFAULT_STATIC_DIR = Path(__file__).parent / "server" / "static"
DEFAULT_INTERVAL_SECONDS = 300
ON_DEMAND_TICK_SECONDS = 3  # 用户的操作（整篇翻译、添加论文）不等下一轮定时运行
INTERACTIVE_TICK_SECONDS = 0.5
_JOIN_TIMEOUT_SECONDS = 10


def run_due(config: LoadedConfig, ctx: AppContext) -> RunReport | None:
    """跑一轮流水线。拿不到运行锁时返回 None。到推送时间才会推送，所以每轮都跑是安全的。"""
    with try_run_lock(config) as acquired:
        if not acquired:
            logger.info("另一个流程正在运行，本轮调度跳过")
            return None
        report = run_scheduled_pipeline(ctx)
    log = logger.info if report.ok else logger.warning
    log("定时运行完成：%s", report.summary().replace("\n", "；"))
    return report


def open_in_browser(url: str, directory: Path) -> Path:
    """通过只有本人可读的跳转页打开启动链接。

    直接把链接交给浏览器时，令牌会出现在 open 等子进程的命令行参数里，本机其他用户用 ps 就能看到。
    """
    directory.mkdir(parents=True, exist_ok=True)
    path = (directory / "reader-launch.html").resolve()
    escaped = html.escape(url, quote=True)
    page = (
        '<!doctype html><meta charset="utf-8">'
        f'<meta http-equiv="refresh" content="0;url={escaped}">'
        f'<a href="{escaped}">打开拾穗领读器</a>'
    )
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(page)
    path.chmod(0o600)  # 文件已存在时 os.open 不会改权限
    webbrowser.open(path.as_uri())
    return path


class Service:
    def __init__(
        self,
        config: LoadedConfig,
        ctx: AppContext,
        *,
        static_dir: Path | None = DEFAULT_STATIC_DIR,
        port: int = 0,
        interval_seconds: int = DEFAULT_INTERVAL_SECONDS,
        secrets: SecretStore | None = None,
    ) -> None:
        self._config = config
        self._ctx = ctx
        self._models = ModelRuntime(config, ctx, secrets or SystemSecretStore())
        self._static_dir = static_dir
        self._port = port
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._interactive_ready = threading.Event()
        self._threads: list[threading.Thread] = []
        self._server: uvicorn.Server | None = None
        self._codex_workspace: CodexWorkspace | None = None
        self._security: LocalSecurity | None = None
        self._backup_day: date | None = None
        self._backup_path: Path | None = None
        self._seen_inbox = ctx.store.inbox.ready_revision()  # 完成添加后才唤醒处理
        self._clicks: queue.Queue[CardClick] = queue.Queue()
        self._listener: FeishuListener | None = None
        self._update_message: Callable[[str, str], None] | None = None

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._require_security().port}"

    @property
    def launch_url(self) -> str:
        return self._require_security().launch_url

    def _require_security(self) -> LocalSecurity:
        if self._security is None:
            raise RuntimeError("服务还没有启动")
        return self._security

    def start(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if os.name == "nt":  # Windows 上 SO_REUSEADDR 允许别的进程抢占同一端口
            sock.setsockopt(socket.SOL_SOCKET, vars(socket)["SO_EXCLUSIVEADDRUSE"], 1)
        else:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", self._port))
        self._security = LocalSecurity(
            port=sock.getsockname()[1],
            instance_id=load_instance_id(self._config.database_path.parent),
        )
        app = create_app(
            self._ctx,
            self._security,
            self._static_dir,
            context_provider=self._models.snapshot,
            model_settings=self._models,
            topic_settings=self._models,
            system_settings=self._models,
            rubric_settings=self._models.rubric_settings,
            wake_interactive=self._interactive_ready.set,
            agent_directory=self._config.database_path.parent / "agent-workspaces",
        )
        self._codex_workspace = app.state.codex_workspace
        settings = uvicorn.Config(
            app,
            log_level="warning",
            lifespan="off",
            access_log=False,
            server_header=False,
            proxy_headers=False,
        )
        self._server = uvicorn.Server(settings)
        server = self._server
        self._spawn("litgleaner-http", lambda: server.run(sockets=[sock]))
        self._spawn("litgleaner-scheduler", self._schedule)
        self._spawn("litgleaner-interactive", self._serve_interactive)
        self._spawn("litgleaner-institutional-pdf", self._serve_institutional_pdf)
        self._wait_until_listening()
        self._spawn("litgleaner-warm-models", self._warm_models)
        self._spawn("litgleaner-channel", self._listen)

    def _listen(self) -> None:
        try:
            listener, update = build_feishu_listener(self._config, None, self._clicks.put_nowait)
            self._listener, self._update_message = listener, update
            if self._stop.is_set():
                listener.stop()
                return
            listener.start()
        except ConfigError as error:
            if str(error) != "inbound_disabled":
                logger.error("渠道监听配置无效：%s", error)
        except Exception:
            logger.exception("渠道监听失败，领读器和定时流程继续运行")

    def _drain_clicks(self) -> None:
        listener = self._listener
        if listener is None:
            return
        for _ in range(32):
            with try_run_lock(self._config) as acquired:
                if not acquired or self._stop.is_set():
                    return
                try:
                    click = self._clicks.get_nowait()
                except queue.Empty:
                    return
                try:
                    rendered = apply_click(self._models.snapshot(), click, listener.channels)
                except Exception:
                    self._clicks.put_nowait(click)
                    logger.exception("处理渠道点击 %s 失败，将稍后重试", click.event_id)
                    return
            if rendered is not None and click.message_id and self._update_message is not None:
                try:
                    self._update_message(click.message_id, rendered.body)
                except Exception:
                    logger.exception("更新渠道卡片失败，已记录的反馈保留")

    def _warm_models(self) -> None:
        try:
            self._models.warm()
        except Exception:
            logger.exception("预热本机 Agent 和模型列表失败，首次打开选择器时再读取")

    def _spawn(self, name: str, target: Callable[[], object]) -> None:
        thread = threading.Thread(target=target, name=name, daemon=True)
        thread.start()
        self._threads.append(thread)

    def _wait_until_listening(self) -> None:
        server = self._server
        for _ in range(200):
            if server is not None and server.started:
                return
            if self._stop.wait(0.05):
                return
        raise RuntimeError("领读器接口没有在 10 秒内启动")

    def _schedule(self) -> None:
        while not self._stop.is_set():
            self._backup_if_due()
            self._sync_venues_if_due()
            try:
                self._drain_clicks()
                self._models.reload_topics()
                run_due(self._config, self._models.snapshot())
            except Exception:  # 调度线程不能因为一次失败退出，详情写进日志
                logger.exception("定时运行出错")
            self._serve_on_demand(self._interval)

    def _serve_interactive(self) -> None:
        while not self._stop.is_set():
            wait = min(INTERACTIVE_TICK_SECONDS, ON_DEMAND_TICK_SECONDS)
            self._interactive_ready.wait(wait)
            self._interactive_ready.clear()
            if self._stop.is_set():
                return
            try:
                ctx = self._models.snapshot()
                if not has_interactive_work(ctx):
                    continue
                with try_interactive_lock(self._config) as acquired:
                    if acquired:
                        run_interactive(ctx)
            except Exception:
                logger.exception("处理交互任务时出错")

    def _backup_if_due(self) -> None:
        """每天首轮可用调度补一次快照，失败不阻断其他工作，也不提前记为完成。"""
        try:
            now = self._ctx.clock()
            day = now.astimezone(self._config.timezone).date()
            if (
                self._backup_day == day
                and self._backup_path is not None
                and self._backup_path.is_file()
            ):
                return
            with try_run_lock(self._config) as acquired:
                if not acquired:
                    return
                path = ensure_daily_snapshot(
                    self._config.database_path,
                    self._config.backup_dir,
                    keep=self._config.app.backup.keep,
                    now=now,
                    timezone=self._config.timezone,
                )
            self._backup_path, self._backup_day = path, day
            logger.info("每日备份已就绪：%s", path)
        except Exception:
            logger.exception("每日备份失败，将在后续调度重试")

    def _sync_venues_if_due(self) -> None:
        """期刊开放指标每 30 天刷新、新出现的 ISSN 次日补齐；失败保留旧值，次日再试。"""
        try:
            summary = sync_venues_if_due(self._models.snapshot())
            if summary is not None:
                logger.info(
                    "期刊开放指标已同步：更新 %d，失败 %d", summary.updated, len(summary.failed)
                )
        except Exception:
            logger.exception("期刊开放指标同步失败，将在后续调度重试")

    def _serve_institutional_pdf(self) -> None:
        stage = InstitutionalPdfStage()
        while not self._stop.wait(ON_DEMAND_TICK_SECONDS):
            try:
                ctx = self._models.snapshot()
                if ctx.institutional_fulltext is None or not ctx.store.jobs.due(
                    stage.name, ctx.now_iso()
                ):
                    continue
                with try_institutional_pdf_lock(self._config) as acquired:
                    if acquired:
                        run_stage(ctx, stage)
            except Exception:
                logger.exception("处理机构 PDF 下载任务时出错")

    def _serve_on_demand(self, seconds: float) -> None:
        ticks = max(1, int(seconds // ON_DEMAND_TICK_SECONDS))
        for _ in range(ticks):
            if self._stop.wait(min(seconds, ON_DEMAND_TICK_SECONDS)):
                return
            try:
                self._drain_clicks()
                self._run_batch_if_due()
            except Exception:
                logger.exception("处理用户操作时出错")

    def _run_batch_if_due(self) -> None:
        ctx = self._models.snapshot()
        latest = ctx.store.inbox.ready_revision()
        inbox_changed = latest != self._seen_inbox
        if not (inbox_changed or has_batch_on_demand_work(ctx) or has_due_inbox_facts(ctx)):
            return
        with try_run_lock(self._config) as acquired:
            if not acquired:
                return
            run_batch_on_demand(ctx)
            prepare_inbox_papers(ctx, include_extract=True)
        self._seen_inbox = latest

    def stop(self) -> None:
        self._stop.set()
        self._interactive_ready.set()
        if self._listener is not None:
            self._listener.stop()
        if self._server is not None:
            self._server.should_exit = True
        for thread in self._threads:
            thread.join(_JOIN_TIMEOUT_SECONDS)
        self._threads.clear()
        if self._codex_workspace is not None:
            self._codex_workspace.shutdown()
        close_local_agents()

    def request_stop(self) -> None:
        self._stop.set()

    def wait(self) -> None:
        """阻塞到 Ctrl-C。"""
        try:
            while not self._stop.wait(1):
                pass
        except KeyboardInterrupt:
            logger.info("收到中断，正在停止")
        finally:
            self.stop()


def watch_stdin(service: Service, stream: TextIO | None = None) -> threading.Thread:
    source = sys.stdin if stream is None else stream

    def read_until_eof() -> None:
        while source.read(4096):
            pass
        service.request_stop()

    thread = threading.Thread(target=read_until_eof, name="litgleaner-stdin", daemon=True)
    thread.start()
    return thread
