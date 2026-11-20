import threading
import time
from collections.abc import Callable
from concurrent.futures import Future
from contextlib import AbstractContextManager, suppress
from pathlib import Path
from typing import Any

from litgleaner.adapters.llm.codex_session import open_thread, rpc, verify_knowledge_tools
from litgleaner.adapters.llm.local_agent_rpc import RpcProcess
from litgleaner.domain.errors import InvalidRequest, LitGleanerError, TransientError


def _excerpt(value: Any, size: int = 12_000) -> str:
    return value[:size] if isinstance(value, str) else ""


def _item(raw: dict[str, Any]) -> dict[str, str] | None:
    kind = raw.get("type")
    id_ = raw.get("id")
    if not isinstance(id_, str) or not isinstance(kind, str):
        return None
    if kind == "userMessage":
        text = "\n".join(
            _excerpt(part.get("text")) if part.get("type") == "text" else "图片附件"
            for part in raw.get("content", [])
        )
    elif kind == "reasoning":
        text = "\n".join(_excerpt(part) for part in raw.get("summary", []))
    elif kind in {"plan", "agentMessage"}:
        text = _excerpt(raw.get("text"))
    elif kind in {
        "commandExecution",
        "mcpToolCall",
        "fileChange",
        "webSearch",
        "collabAgentToolCall",
    }:
        text = _excerpt(raw.get("command") or raw.get("tool") or raw.get("query"), 1000)
        if kind == "fileChange":
            text = "\n".join(
                _excerpt(change.get("path"), 400) for change in raw.get("changes", [])[:20]
            )
        if kind == "commandExecution":
            output = _excerpt(raw.get("aggregatedOutput"), 4000)
            text = "\n".join(filter(None, [text, output]))
    else:
        return None
    return {
        "id": id_,
        "kind": kind,
        "text": text[:12_000],
        "status": _excerpt(raw.get("status"), 60),
    }


def history(process: RpcProcess, thread_id: str) -> list[dict[str, str]]:
    page = rpc(
        process,
        "thread/turns/list",
        {
            "threadId": thread_id,
            "limit": 10,
            "sortDirection": "desc",
            "itemsView": "full",
        },
    )
    return [
        item
        for turn in reversed(page.get("data", []))
        for raw in turn.get("items", [])
        if (item := _item(raw)) is not None
    ][-120:]


def _reject(method: str) -> dict[str, Any] | None:
    if method == "item/permissions/requestApproval":
        return {"permissions": {}, "scope": "turn"}
    if method == "mcpServer/elicitation/request":
        return {"action": "decline"}
    if method in {"item/tool/requestUserInput", "tool/requestUserInput"}:
        return {"answers": {}}
    if method in {"item/commandExecution/requestApproval", "item/fileChange/requestApproval"}:
        return {"decision": "decline"}
    return None


class LiveTurn:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.turn_id: str | None = None
        self.process: RpcProcess | None = None
        self.items: dict[str, dict[str, str]] = {}
        self.approvals: dict[str, dict[str, Any]] = {}
        self.file_changes: dict[str, list[str]] = {}
        self.workspace: Path | None = None
        self.status = "starting"
        self.message: str | None = None
        self.stopping = False
        self.next_control = 0
        self.controls: dict[str, Future[bool]] = {}

    @property
    def running(self) -> bool:
        return self.status in {"starting", "inProgress"}

    def snapshot(self) -> dict[str, Any]:
        with self.lock:
            return {
                "items": list(self.items.values()),
                "running": self.running,
                "can_control": self.turn_id is not None and self.running and not self.stopping,
                "status": self.status,
                "notice": self.message,
                "approvals": [
                    {
                        "id": key,
                        "method": value["method"],
                        "detail": value["detail"],
                        "allow": value["allow"],
                    }
                    for key, value in self.approvals.items()
                ],
            }

    def _append(self, id_: str, kind: str, delta: str) -> None:
        current = self.items.get(id_, {"id": id_, "kind": kind, "text": "", "status": "inProgress"})
        self.items[id_] = {**current, "text": (current["text"] + delta)[:12_000]}
        if len(self.items) > 120:
            self.items.pop(next(iter(self.items)))

    def _approval(self, process: RpcProcess, message: dict[str, Any], thread_id: str) -> None:
        method = message["method"]
        params = message.get("params", {})
        id_ = message["id"]
        if params.get("threadId") != thread_id or (result := _reject(method)) is None:
            process.send({"id": id_, "error": {"code": -32601, "message": "Unsupported request"}})
            return
        if params.get("turnId") not in {None, self.turn_id} or len(self.approvals) >= 12:
            process.send({"id": id_, "result": result})
            return
        # 只接受工作区内可见的文件补丁，所有提升沙箱权限的请求只能拒绝。
        allow = False
        if method == "item/fileChange/requestApproval" and not params.get("grantRoot"):
            paths = self.file_changes.get(params.get("itemId"), [])
            root = self.workspace
            if paths and root:
                allow = all((root / path).resolve().is_relative_to(root) for path in paths)
        self.approvals[str(id_)] = {
            "id": id_,
            "method": method,
            "allow": allow,
            "detail": _excerpt(
                params.get("command") or params.get("reason") or params.get("message"), 2000
            ),
            "reject": result,
            "item": params.get("itemId"),
        }

    def _record_item(self, raw: dict[str, Any], *, started: bool) -> None:
        item = _item(raw)
        if item is None:
            return
        if item["kind"] == "fileChange":
            if started:
                changes = raw.get("changes", [])
                if 0 < len(changes) <= 30:
                    paths = []
                    for change in changes:
                        paths.append(change.get("path"))
                        kind = change.get("kind", {})
                        if kind.get("move_path") is not None:
                            paths.append(kind["move_path"])
                    if all(isinstance(path, str) for path in paths):
                        self.file_changes[item["id"]] = paths
            else:
                self.file_changes.pop(item["id"], None)
        existing = self.items.get(item["id"])
        if existing and not item["text"]:
            item["text"] = existing["text"]
        self.items[item["id"]] = item
        if len(self.items) > 120:
            self.items.pop(next(iter(self.items)))

    def _event(self, process: RpcProcess, message: dict[str, Any], thread_id: str) -> None:
        method = message.get("method")
        if "id" in message:
            if method:
                self._approval(process, message, thread_id)
            elif control := self.controls.pop(str(message["id"]), None):
                control.set_result("error" not in message)
            return
        params = message.get("params", {})
        if params.get("threadId") != thread_id:
            return
        if method in {"item/started", "item/completed"}:
            self._record_item(params["item"], started=method == "item/started")
        elif method in {
            "item/agentMessage/delta",
            "item/plan/delta",
            "item/commandExecution/outputDelta",
        }:
            kind = {
                "item/agentMessage/delta": "agentMessage",
                "item/plan/delta": "plan",
                "item/commandExecution/outputDelta": "commandExecution",
            }[method]
            self._append(params["itemId"], kind, _excerpt(params["delta"]))
        elif method == "warning" and "Code Mode is unavailable" in str(params.get("message", "")):
            self.message = "此模型的 Codex 工具运行组件不可用，请检查 Codex 安装或更换模型。"
        elif method == "serverRequest/resolved":
            self.approvals.pop(str(params.get("requestId")), None)
            self.file_changes.pop(str(params.get("itemId")), None)
        elif method == "turn/completed" and params["turn"]["id"] == self.turn_id:
            self.status = params["turn"]["status"]
            if self.status == "failed":
                self.message = "Codex 未完成本轮。请检查本机登录、模型及额度后继续。"

    def run(
        self,
        workspace: Path,
        connector: Callable[[], AbstractContextManager[RpcProcess]],
        thread_id: str | None,
        persist: Callable[[str], None],
        prepare: Callable[[], dict[str, Any]],
    ) -> None:
        self.workspace = workspace
        try:
            params = prepare()
            with connector() as process:
                with self.lock:
                    self.process = process
                native_id = open_thread(process, workspace, thread_id)
                verify_knowledge_tools(process, native_id)
                previous = history(process, native_id) if thread_id else []
                with self.lock:
                    self.items = {item["id"]: item for item in previous}
                started = rpc(process, "turn/start", {"threadId": native_id, **params})
                persist(native_id)
                with self.lock:
                    self.turn_id = started["turn"]["id"]
                    self.status = "inProgress"
                self._receive_turn(process, native_id)
        except (LitGleanerError, OSError, KeyError, TypeError, AttributeError, ValueError) as error:
            with self.lock:
                self.status = "failed"
                self.message = (
                    str(error)
                    if isinstance(error, InvalidRequest)
                    else ("Codex 连接中断。可以重新打开会话查看已有进度。")
                )
        finally:
            with self.lock:
                self.process = None
                self.approvals.clear()
                for control in self.controls.values():
                    control.set_result(False)
                self.controls.clear()

    def _receive_turn(self, process: RpcProcess, native_id: str) -> None:
        deadline = time.monotonic() + 900
        while self.running or self.controls:
            event_deadline = deadline if self.running else min(deadline, time.monotonic() + 2)
            try:
                message = process.next_message(event_deadline)
            except TransientError:
                if self.running:
                    raise
                break
            with self.lock:
                self._event(process, message, native_id)

    def _control(self, thread_id: str, method: str, text: str | None = None) -> None:
        with self.lock:
            if self.process is None or self.turn_id is None or not self.running or self.stopping:
                raise InvalidRequest("当前回合已结束或还未准备好")
            if len(self.controls) >= 4:
                raise InvalidRequest("上一条 Codex 指令正在确认")
            self.next_control += 1
            key = f"control-{self.next_control}"
            params: dict[str, Any] = {"threadId": thread_id}
            if method == "turn/interrupt":
                params["turnId"] = self.turn_id
                self.stopping = True
            else:
                params["expectedTurnId"] = self.turn_id
                params["input"] = [{"type": "text", "text": text}]
            result: Future[bool] = Future()
            self.controls[key] = result
            try:
                self.process.send({"id": key, "method": method, "params": params})
            except TransientError:
                self.controls.pop(key)
                self.stopping = False
                raise InvalidRequest("Codex 连接已断开，指令没有送达") from None
        try:
            accepted = result.result(timeout=8)
        except TimeoutError:
            accepted = False
        finally:
            with self.lock:
                self.controls.pop(key, None)
        if not accepted:
            with self.lock:
                self.stopping = False
            raise InvalidRequest("Codex 未确认指令，请查看会话进度")

    def stop(self, thread_id: str) -> None:
        self._control(thread_id, "turn/interrupt")

    def steer(self, thread_id: str, text: str) -> None:
        if not text.strip():
            raise InvalidRequest("请输入要追加的指令")
        self._control(thread_id, "turn/steer", text.strip())

    def decide(self, key: str, accept: bool) -> None:
        with self.lock:
            approval = self.approvals.get(key)
            if self.process is None or approval is None:
                raise InvalidRequest("此审批已结束")
            if accept:
                root = self.workspace
                paths = self.file_changes.get(approval["item"], [])
                if not (
                    approval["allow"]
                    and root
                    and paths
                    and all((root / path).resolve().is_relative_to(root) for path in paths)
                ):
                    raise InvalidRequest("此操作需要超出拾穗工作区的权限")
            try:
                self.process.send(
                    {
                        "id": approval["id"],
                        "result": {"decision": "accept"} if accept else approval["reject"],
                    }
                )
            except TransientError:
                raise InvalidRequest("Codex 连接已断开，审批没有送达") from None
            self.approvals.pop(key)

    def shutdown(self) -> None:
        with self.lock:
            process = self.process
        if process is not None:
            with suppress(OSError):
                process.close()
