import json
import os
import subprocess
import sys
import time
from pathlib import Path


def send(message):
    sys.stdout.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
    sys.stdout.flush()


def update(kind, text=""):
    send(
        {
            "method": "session/update",
            "params": {
                "sessionId": "test-session",
                "update": {"sessionUpdate": kind, "content": {"type": "text", "text": text}},
            },
        }
    )


def prompt(request, scenario, log):
    update("agent_thought_chunk", "private reasoning")
    update("agent_message_chunk", '{"ok":' if scenario == "probe" else '{"answer":')
    if scenario in {"tool_call", "tool_call_update"}:
        child = subprocess.Popen(
            [sys.executable, "-c", "import time; time.sleep(60)"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        log.with_suffix(".pid").write_text(str(child.pid))
        update(scenario)
        time.sleep(60)
    if scenario == "timeout":
        time.sleep(60)
    if scenario == "eof":
        sys.exit(0)
    if scenario == "permission":
        send({"id": 999, "method": "session/request_permission", "params": {}})
        reply = json.loads(sys.stdin.readline())
        assert reply["result"] == {"outcome": {"outcome": "cancelled"}}
        with log.open("a") as output:
            output.write(json.dumps(reply) + "\n")
    update("agent_message_chunk", "true}" if scenario == "probe" else '"safe"}')
    send(
        {
            "id": request["id"],
            "result": {
                "stopReason": "cancelled" if scenario == "cancelled" else "end_turn",
                "usage": {"inputTokens": 12, "outputTokens": 5},
            },
        }
    )


def main():
    scenario, log_path = sys.argv[1:3]
    log = Path(log_path)
    if scenario == "malformed":
        sys.stdout.write("not-json\n\n[]\n")
        sys.stdout.flush()
    for line in sys.stdin:
        request = json.loads(line)
        with log.open("a") as output:
            output.write(json.dumps(request) + "\n")
        method, params = request.get("method"), request.get("params", {})
        if method == "initialize":
            assert params["clientCapabilities"] == {
                "fs": {"readTextFile": False, "writeTextFile": False},
                "terminal": False,
            }
            result = {"protocolVersion": 1}
        elif method == "session/new":
            assert params["mcpServers"] == []
            assert Path(params["cwd"]) == Path.cwd()
            assert list(Path.cwd().iterdir()) == []
            if os.name != "nt":
                assert Path.cwd().stat().st_mode & 0o777 == 0o700
            mode = "plan" if scenario == "plan" else "read-only"
            result = {"sessionId": "test-session", "modes": {"availableModes": [{"id": mode}]}}
        elif method == "session/set_mode":
            assert params["modeId"] == ("plan" if scenario == "plan" else "read-only")
            result = {}
        elif method == "session/prompt":
            prompt(request, scenario, log)
            continue
        else:
            continue
        send({"id": request["id"], "result": result})


if __name__ == "__main__":
    main()
