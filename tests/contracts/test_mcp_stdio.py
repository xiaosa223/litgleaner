import json
from io import StringIO

from litgleaner.mcp_server import serve_stdio


class CountingStream(StringIO):
    flushes = 0

    def flush(self):
        self.flushes += 1
        super().flush()


def test_stdio_flushes_each_response_and_ignores_notifications():
    stdin = StringIO(
        '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
        '{"jsonrpc":"2.0","method":"ping","id":"x"}\n'
        '{"jsonrpc":"2.0","method":"unspecified","id":4}\n'
        '{"jsonrpc":"2.0","method":"ping","params":"bad","id":5}\n'
        '{"jsonrpc":"2.0","method":"tools/call","params":{"name":"get_profile"},"id":6}\n'
    )
    output = CountingStream()

    def handler(_name, _args):
        raise ValueError("Tool unavailable")

    serve_stdio(stdin, output, handler)
    ping, unknown, bad_params, tool_error = map(json.loads, output.getvalue().splitlines())
    assert output.flushes == 4
    assert ping == {"jsonrpc": "2.0", "id": "x", "result": {}}
    assert unknown["error"]["code"] == -32601
    assert bad_params["error"]["code"] == -32602
    assert tool_error["result"]["isError"] is True
    assert tool_error["result"]["content"][0]["text"] == "Tool unavailable"


def test_profile_and_comparison_stdio_signatures():
    requests = (
        ("get_profile", {}),
        ("get_profile", {"topic_id": "topic"}),
        ("comparison_table", {"topic_id": "topic"}),
        ("comparison_table", {"paper_ids": ["one", "two"]}),
        ("comparison_table", {"paper_ids": ["one", "two"], "topic_id": "topic"}),
    )
    stdin = StringIO(
        "".join(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": index,
                    "method": "tools/call",
                    "params": {"name": name, "arguments": args},
                }
            )
            + "\n"
            for index, (name, args) in enumerate(requests)
        )
    )
    output = StringIO()
    called = []

    def handler(name, args):
        called.append((name, args))
        return {}

    serve_stdio(stdin, output, handler)
    assert called == [requests[0], requests[3], requests[4]]
    results = [json.loads(line) for line in output.getvalue().splitlines()]
    assert results[1]["error"]["code"] == results[2]["error"]["code"] == -32602
