"""Line-delimited JSON-RPC transport for the local read-only tools."""

import json
import logging
from collections.abc import Callable
from typing import Any, TextIO

_LOG = logging.getLogger(__name__)
_PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
_TEXT = {"type": "string", "minLength": 1}
_DATE = {**_TEXT, "format": "date"}
_LIMIT = {"type": "integer", "minimum": 1, "maximum": 100}
_TOPIC = {"topic_id": _TEXT}
_PAPER_IDS = {"type": "array", "items": _TEXT, "minItems": 2, "maxItems": 10, "uniqueItems": True}


def _tool(
    name: str, description: str, properties: dict[str, Any], *required: str
) -> dict[str, Any]:
    return {
        "name": name,
        "description": description,
        "inputSchema": {
            "type": "object",
            "properties": properties,
            "required": list(required),
            "additionalProperties": False,
        },
        "annotations": {"readOnlyHint": True, "openWorldHint": False},
    }


TOOLS = (
    _tool("get_profile", "Summarize local topics and rubrics.", {}),
    _tool(
        "list_recommendations",
        "List stored paper recommendations.",
        {**_TOPIC, "tier": _TEXT, "since": _DATE, "limit": _LIMIT},
    ),
    _tool(
        "get_paper", "Read paper metadata, card and assessments.", {"paper_id": _TEXT}, "paper_id"
    ),
    _tool(
        "search_archive",
        "Search locally archived and saved papers.",
        {"query": _TEXT, **_TOPIC, "limit": _LIMIT},
        "query",
    ),
    _tool(
        "related_papers",
        "Read stored paper relations.",
        {"paper_id": _TEXT, "limit": _LIMIT},
        "paper_id",
    ),
    _tool(
        "comparison_table",
        "Compare 2 to 10 papers across stored assessment dimensions.",
        {"paper_ids": _PAPER_IDS, **_TOPIC},
        "paper_ids",
    ),
)
_SCHEMAS = {tool["name"]: tool["inputSchema"] for tool in TOOLS}
ToolHandler = Callable[[str, dict[str, Any]], object]


class _RpcError(Exception):
    def __init__(self, code: int, message: str) -> None:
        super().__init__(message)
        self.code = code


def _valid(value: object, schema: dict[str, Any]) -> bool:
    match schema["type"]:
        case "string":
            return isinstance(value, str) and bool(value.strip())
        case "integer":
            return type(value) is int and schema["minimum"] <= value <= schema["maximum"]
        case "array":
            return (
                isinstance(value, list)
                and schema["minItems"] <= len(value) <= schema["maxItems"]
                and all(_valid(item, schema["items"]) for item in value)
                and len(set(value)) == len(value)
            )
        case _:
            return False


def _call(params: dict[str, Any], handler: ToolHandler) -> dict[str, Any]:
    name, args = params.get("name"), params.get("arguments", {})
    if not isinstance(name, str) or name not in _SCHEMAS:
        raise _RpcError(-32602, "Unknown tool")
    schema = _SCHEMAS[name]
    properties = schema["properties"]
    if (
        not isinstance(args, dict)
        or not set(schema["required"]) <= args.keys()
        or any(
            key not in properties or not _valid(value, properties[key])
            for key, value in args.items()
        )
    ):
        raise _RpcError(-32602, "Invalid tool arguments")
    try:
        data = handler(name, args)
    except ValueError as error:
        return {"content": [{"type": "text", "text": str(error)}], "isError": True}
    return {"content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False)}]}


def _dispatch(method: str, params: dict[str, Any], handler: ToolHandler) -> dict[str, Any]:
    match method:
        case "initialize":
            version = params.get("protocolVersion")
            return {
                "protocolVersion": version if version in _PROTOCOLS else _PROTOCOLS[0],
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "litgleaner", "version": "1.0.0"},
            }
        case "notifications/initialized" | "ping":
            return {}
        case "tools/list":
            return {"tools": TOOLS}
        case "tools/call":
            return _call(params, handler)
        case _:
            raise _RpcError(-32601, "Method not found")


def _error(request_id: object, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _response(message: object, handler: ToolHandler) -> dict[str, Any] | None:
    if (
        not isinstance(message, dict)
        or message.get("jsonrpc") != "2.0"
        or not isinstance(method := message.get("method"), str)
    ):
        return _error(None, -32600, "Invalid Request")
    if "id" not in message:
        return None
    request_id = message["id"]
    if request_id is not None and type(request_id) not in (str, int, float):
        return _error(None, -32600, "Invalid Request")
    params = message.get("params", {})
    try:
        if not isinstance(params, dict):
            raise _RpcError(-32602, "Invalid params")
        return {"jsonrpc": "2.0", "id": request_id, "result": _dispatch(method, params, handler)}
    except _RpcError as error:
        return _error(request_id, error.code, str(error))
    except Exception:
        _LOG.error("MCP request failed")
        return _error(request_id, -32603, "Internal error")


def _invalid_constant(value: str) -> None:
    raise ValueError(value)


def serve_stdio(stdin: TextIO, stdout: TextIO, handler: ToolHandler) -> None:
    for line in stdin:
        response: dict[str, Any] | None
        try:
            message = json.loads(line, parse_constant=_invalid_constant)
        except ValueError:
            response = _error(None, -32700, "Parse error")
        else:
            response = _response(message, handler)
        if response is not None:
            stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            stdout.flush()
