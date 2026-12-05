import json
import os
import sys
import tempfile
import time
from pathlib import Path

FIXTURES = Path(__file__).parents[1] / "fixtures" / "structured_streaming"
RECORDED_THREAD = "01a1f69e-4fd6-78f2-be79-ec8221b1c4ac"


def log(event: str, **fields: object) -> None:
    target = os.environ.get("FAKE_AGENT_LOG")
    if target:
        record = {"event": event, "pid": os.getpid(), **fields}
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=target,
            prefix=f"{time.monotonic_ns():020d}-",
            suffix=".tmp",
            delete=False,
        ) as handle:
            json.dump(record, handle, ensure_ascii=False)
        path = Path(handle.name)
        path.rename(path.with_suffix(".json"))


def emit(message: object) -> None:
    sys.stdout.write(json.dumps(message, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def recorded(name: str) -> list[dict]:
    return [json.loads(line) for line in (FIXTURES / name).read_text().splitlines() if line]


def cli() -> None:
    log("spawn", args=sys.argv[1:])
    line = sys.stdin.readline()
    if not line:
        sys.exit(1)
    log("input", message=json.loads(line))
    if os.environ.get("FAKE_FAIL") == "1":
        sys.stdout.write("private-paper\n")
        sys.stderr.write("sk-secret\n")
        sys.exit(1)
    fixture = Path(os.environ["FAKE_AGENT_FIXTURE"])
    for raw in fixture.read_text().splitlines():
        event = json.loads(raw)
        if "dir" in event:
            if event["dir"] == "recv":
                emit(event["msg"])
        else:
            emit(event)
    if os.environ.get("FAKE_HANG") == "1":
        time.sleep(30)


def turn_events(thread: str) -> list[dict]:
    custom = os.environ.get("FAKE_TURN_FIXTURE")
    if custom:
        messages = [json.loads(line) for line in Path(custom).read_text().splitlines() if line]
    else:
        session = recorded("codex_app_server.jsonl")
        start = next(
            i for i, e in enumerate(session) if e["dir"] == "recv" and e["msg"].get("id") == 3
        )
        messages = [e["msg"] for e in session[start + 1 :]]
    text = json.dumps(messages, ensure_ascii=False)
    return json.loads(text.replace(RECORDED_THREAD, thread))


def hostile(thread: str) -> list[dict]:
    kind = os.environ.get("FAKE_HOSTILE")
    if kind == "tool":
        item = {"type": "commandExecution", "id": "x", "command": "cat secrets"}
        return [{"method": "item/started", "params": {"threadId": thread, "item": item}}]
    if kind == "request":
        return [{"id": 99, "method": "item/commandExecution/requestApproval", "params": {}}]
    if kind == "error":
        error = {"message": "upstream", "codexErrorInfo": None}
        params = {"threadId": thread, "turnId": "t", "error": error, "willRetry": False}
        return [{"method": "error", "params": params}]
    return []


def run_turn(message: dict, thread: str, turns: int) -> None:
    params = message["params"]
    log(
        "turn",
        thread=thread,
        effort=params.get("effort"),
        schema="outputSchema" in params,
        inputs=[item["type"] for item in params["input"]],
    )
    emit(
        {"id": message["id"], "result": {"turn": {"id": "t", "items": [], "status": "inProgress"}}}
    )
    delay = float(os.environ.get("FAKE_DELAY", "0"))
    for event in hostile(thread) + turn_events(thread):
        if event.get("method") == "item/agentMessage/delta":
            time.sleep(delay)
            if os.environ.get("FAKE_CRASH_MID_TURN") == "1":
                os._exit(3)
        if event.get("method") == "turn/completed":
            log("turn_end", thread=thread)
        emit(event)
    limit = int(os.environ.get("FAKE_EXIT_AFTER_TURNS") or 0)
    if limit and turns >= limit:
        sys.exit(0)


def app_server() -> None:
    log("spawn", args=sys.argv[1:])
    session = recorded("codex_app_server.jsonl")
    initialized = next(
        e["msg"]["result"] for e in session if e["dir"] == "recv" and e["msg"].get("id") == 1
    )
    threads = 0
    turns = 0
    for line in sys.stdin:
        message = json.loads(line)
        method = message.get("method")
        if method == "initialize":
            emit({"id": message["id"], "result": initialized})
        elif method == "thread/start":
            threads += 1
            thread = f"thread-{os.getpid()}-{threads}"
            log("thread", thread=thread, params=message["params"])
            emit({"id": message["id"], "result": {"thread": {"id": thread}}})
        elif method == "turn/start":
            turns += 1
            run_turn(message, message["params"]["threadId"], turns)


if __name__ == "__main__":
    app_server() if "app-server" in sys.argv[1:] else cli()
