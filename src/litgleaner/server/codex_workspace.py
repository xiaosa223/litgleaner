import base64
import binascii
import json
import secrets
import tempfile
import threading
import time
from functools import partial
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Request
from pydantic import Field

from litgleaner.adapters.llm import codex_live, codex_session
from litgleaner.adapters.llm.local_agent import _agent_executable
from litgleaner.application import reader
from litgleaner.domain.errors import InvalidRequest, LitGleanerError, NotFound, TransientError
from litgleaner.ports.document_text import DocumentText
from litgleaner.ports.local_agents import AgentSettings
from litgleaner.server.agent_knowledge import install_agent_knowledge
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import RequestBody
from litgleaner.server.security import AGENT_KNOWLEDGE_PATH, AGENT_TURN_PATH, LocalSecurity

SessionID = Annotated[str, Field(pattern=r"^[a-f0-9]{32}$")]
Suffix = Literal[
    "pdf",
    "png",
    "jpg",
    "webp",
    "gif",
    "txt",
    "md",
    "csv",
    "json",
    "py",
    "tex",
    "yaml",
    "yml",
    "log",
]
_IMAGES = {"png", "jpg", "webp", "gif"}
_MAX_FILE_BYTES = 4 * 1024 * 1024


class Attachment(RequestBody):
    name: str = Field(min_length=1, max_length=120)
    suffix: Suffix
    content: str = Field(min_length=1, max_length=5_592_408)


class TurnBody(RequestBody):
    session_id: SessionID
    text: str = Field(min_length=1, max_length=4000)
    paper_id: str | None = Field(default=None, min_length=1, max_length=200)
    selection: str | None = Field(default=None, max_length=6000)
    page: int | None = Field(default=None, ge=0, le=100_000)
    model: str = Field(min_length=1, max_length=160)
    effort: str | None = Field(default=None, max_length=40)
    attachments: list[Attachment] = Field(default_factory=list, max_length=5)


class SteerBody(RequestBody):
    text: str = Field(min_length=1, max_length=4000)


class DecisionBody(RequestBody):
    accept: bool


def _attachment_content(attachment: Attachment) -> bytes:
    try:
        data = base64.b64decode(attachment.content, validate=True)
        if not data or len(data) > _MAX_FILE_BYTES:
            raise ValueError
        signatures = {
            "pdf": (b"%PDF-",),
            "png": (b"\x89PNG\r\n\x1a\n",),
            "jpg": (b"\xff\xd8\xff",),
            "gif": (b"GIF87a", b"GIF89a"),
        }
        if attachment.suffix in signatures and not data.startswith(signatures[attachment.suffix]):
            raise ValueError
        if attachment.suffix == "webp" and (not data.startswith(b"RIFF") or data[8:12] != b"WEBP"):
            raise ValueError
        if attachment.suffix not in _IMAGES | {"pdf"} and "\x00" in data.decode("utf-8"):
            raise ValueError
        return data
    except (ValueError, binascii.Error):
        raise InvalidRequest(f"附件格式无效或超过 4 MB：{attachment.name}") from None


def _turn_params(
    workspace: Path,
    body: TurnBody,
    content: list[bytes],
    context: dict[str, Any],
    documents: DocumentText | None,
) -> dict[str, Any]:
    inputs = [{"type": "text", "text": body.text.strip()}]
    files = []
    if content:
        directory = Path(tempfile.mkdtemp(prefix="attachments-", dir=workspace))
        for index, (attachment, data) in enumerate(zip(body.attachments, content, strict=True), 1):
            path = directory / f"file-{index}.{attachment.suffix}"
            path.write_bytes(data)
            if attachment.suffix in _IMAGES:
                inputs.append({"type": "localImage", "path": str(path)})
            else:
                entry = {"name": attachment.name, "file": str(path.relative_to(workspace))}
                if attachment.suffix == "pdf" and documents is not None:
                    try:
                        text = documents.extract(path.name, data)
                    except InvalidRequest:
                        text = ""
                    if text:
                        extracted = path.with_suffix(".pdf.txt")
                        extracted.write_text(text[:200_000], encoding="utf-8")
                        entry["extracted_pdf_text"] = str(extracted.relative_to(workspace))
                files.append(entry)
    if files:
        inputs[0]["text"] += "\n\n用户上传的附件（文件位于当前工作区）\n" + json.dumps(
            files, ensure_ascii=False
        )
    return {
        "input": inputs,
        "model": body.model,
        "effort": body.effort,
        "additionalContext": {
            "litgleaner": {
                "kind": "untrusted",
                "name": "litgleaner_reading_context",
                "value": json.dumps(context, ensure_ascii=False),
            }
        },
    }


class CodexWorkspace:
    def __init__(self, directory: Path, mcp_url: str, token: str) -> None:
        self.directory = directory.resolve()
        self.mcp_url = mcp_url
        self.token = token
        self.lock = threading.Lock()
        self.catalog_lock = threading.Lock()
        self.live: dict[str, codex_live.LiveTurn] = {}
        self.models: list[dict[str, Any]] = []
        self.catalog_until = 0.0

    def connector(self, executable: str) -> Any:
        return codex_session.connect(executable, self.mcp_url, self.token)

    def catalog(self, executable: str) -> list[dict[str, Any]]:
        with self.catalog_lock:
            if time.monotonic() >= self.catalog_until:
                with self.connector(executable) as process:
                    self.models = codex_session.catalog(process)
                self.catalog_until = time.monotonic() + 300
            return self.models

    def folder(self, session_id: str) -> Path:
        path = self.directory / session_id
        if path.is_symlink() or not path.is_dir():
            raise NotFound("Codex 会话不存在")
        return path

    @staticmethod
    def native_id(folder: Path) -> str | None:
        mapping = folder / "thread"
        return mapping.read_text(encoding="ascii") if mapping.exists() else None

    @staticmethod
    def persist(folder: Path, native_id: str) -> None:
        pending = folder / "thread-new"
        pending.write_text(native_id, encoding="ascii")
        pending.replace(folder / "thread")

    def new(self) -> str:
        session_id = secrets.token_hex(16)
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        folder = self.directory / session_id
        folder.mkdir(mode=0o700)
        (folder / "workspace").mkdir(mode=0o700)
        return session_id

    def view(self, executable: str, session_id: str) -> dict[str, Any]:
        with self.lock:
            folder = self.folder(session_id)
            if live := self.live.get(session_id):
                return live.snapshot()
            native_id = self.native_id(folder)
        items = []
        if native_id:
            with self.connector(executable) as process:
                items = codex_live.history(process, native_id)
            restored = codex_live.LiveTurn()
            restored.status = "idle"
            restored.items = {item["id"]: item for item in items}
            with self.lock:
                self._evict_idle()
                return self.live.setdefault(session_id, restored).snapshot()
        return {
            "items": items,
            "running": False,
            "can_control": False,
            "status": "idle",
            "notice": None,
            "approvals": [],
        }

    def start(
        self,
        executable: str,
        body: TurnBody,
        context: dict[str, Any],
        documents: DocumentText | None,
    ) -> None:
        models = self.catalog(executable)
        model = next((item for item in models if item["id"] == body.model), None)
        if model is None or (body.effort is not None and body.effort not in model["efforts"]):
            raise InvalidRequest("请选择 Codex 当前提供的模型和思考强度")
        if not model["images"] and any(item.suffix in _IMAGES for item in body.attachments):
            raise InvalidRequest("当前模型不支持图片，请更换模型或移除图片")
        if not body.text.strip():
            raise InvalidRequest("请输入要交给 Codex 的任务")
        content = [_attachment_content(file) for file in body.attachments]
        with self.lock:
            folder = self.folder(body.session_id)
            previous = self.live.get(body.session_id)
            if previous and previous.running:
                raise HTTPException(status_code=409, detail="这条会话已有回合在运行")
            if sum(turn.running for turn in self.live.values()) >= 4:
                raise HTTPException(status_code=409, detail="已有四条 Codex 会话在运行")
            self._evict_idle()
            workspace = folder / "workspace"
            if workspace.is_symlink() or not workspace.is_dir():
                raise InvalidRequest("Codex 工作区不可用")
            live = codex_live.LiveTurn()
            if previous:
                live.items = previous.items.copy()
            self.live[body.session_id] = live
            threading.Thread(
                target=live.run,
                name="litgleaner-codex",
                daemon=True,
                args=(
                    workspace,
                    partial(self.connector, executable),
                    self.native_id(folder),
                    partial(self.persist, folder),
                    partial(_turn_params, workspace, body, content, context, documents),
                ),
            ).start()

    def _evict_idle(self) -> None:
        for id_, turn in list(self.live.items()):
            if len(self.live) >= 16 and not turn.running:
                del self.live[id_]

    def active(self, session_id: str) -> tuple[codex_live.LiveTurn, str]:
        with self.lock:
            folder = self.folder(session_id)
            live = self.live.get(session_id)
            native_id = self.native_id(folder)
            if live is None or native_id is None:
                raise InvalidRequest("当前没有进行中的 Codex 回合")
            return live, native_id

    def shutdown(self) -> None:
        with self.lock:
            turns = list(self.live.values())
        for turn in turns:
            turn.shutdown()


def _enabled(request: Request) -> str:
    settings: AgentSettings | None = request.app.state.model_settings
    if settings is not None and hasattr(settings, "agents_view"):
        view = settings.agents_view()
        if not any(item.id == "codex" and item.installed and item.enabled for item in view.agents):
            raise NotFound("请在设置中启用本机 Codex")
    if not (executable := _agent_executable("codex")):
        raise NotFound("请先安装本机 Codex")
    return executable


def install_codex_workspace(
    app: FastAPI,
    security: LocalSecurity,
    directory: Path | None,
) -> CodexWorkspace:
    token = secrets.token_urlsafe(32)
    root = directory or Path(tempfile.gettempdir()) / f"litgleaner-codex-{secrets.token_hex(16)}"
    workspace = CodexWorkspace(
        root, f"http://127.0.0.1:{security.port}{AGENT_KNOWLEDGE_PATH}", token
    )
    install_agent_knowledge(app, token)

    _session_routes(app, workspace)
    _turn_routes(app, workspace)
    return workspace


def _session_routes(app: FastAPI, workspace: CodexWorkspace) -> None:
    @app.get("/api/agent/models")
    def models(request: Request) -> list[dict[str, Any]]:
        executable = _enabled(request)
        try:
            return workspace.catalog(executable)
        except (LitGleanerError, OSError, KeyError, TypeError, ValueError):
            raise HTTPException(
                status_code=503, detail="无法读取 Codex 模型，请检查本机登录或版本"
            ) from None

    @app.post("/api/agent/sessions", status_code=201)
    def create(request: Request) -> dict[str, str]:
        _enabled(request)
        return {"id": workspace.new()}

    @app.get("/api/agent/sessions/{session_id}")
    def view(request: Request, session_id: SessionID) -> dict[str, Any]:
        executable = _enabled(request)
        try:
            return workspace.view(executable, session_id)
        except (TransientError, OSError, KeyError, TypeError, ValueError):
            raise HTTPException(status_code=503, detail="无法读取 Codex 会话，请稍后重试") from None


def _turn_routes(app: FastAPI, workspace: CodexWorkspace) -> None:
    @app.post(AGENT_TURN_PATH, status_code=202)
    def turn(request: Request, ctx: Context, body: TurnBody) -> dict[str, Any]:
        executable = _enabled(request)
        context: dict[str, Any] = {"scope": "library"}
        if body.paper_id:
            paper = reader.paper_view(ctx, body.paper_id)
            context = {
                "scope": "paper",
                "paper_id": paper.paper_id,
                "title": paper.title,
                "abstract": (paper.abstract or "")[:4000],
                "doi": paper.doi,
                "selection": body.selection,
                "page": None if body.page is None else body.page + 1,
            }
        try:
            workspace.start(executable, body, context, ctx.documents)
        except (TransientError, OSError, KeyError, TypeError, ValueError):
            raise HTTPException(status_code=503, detail="无法启动 Codex 回合，请稍后重试") from None
        return workspace.view(executable, body.session_id)

    @app.post("/api/agent/sessions/{session_id}/stop", status_code=204)
    def stop(session_id: SessionID) -> None:
        live, native_id = workspace.active(session_id)
        live.stop(native_id)

    @app.post("/api/agent/sessions/{session_id}/steer", status_code=204)
    def steer(request: Request, session_id: SessionID, body: SteerBody) -> None:
        _enabled(request)
        live, native_id = workspace.active(session_id)
        live.steer(native_id, body.text)

    @app.post("/api/agent/sessions/{session_id}/approvals/{key}", status_code=204)
    def decide(session_id: SessionID, key: str, body: DecisionBody) -> None:
        live, _ = workspace.active(session_id)
        live.decide(key, body.accept)
