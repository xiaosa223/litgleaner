import hmac
import json
from dataclasses import asdict
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse
from pydantic import Field, ValidationError

from litgleaner.application import reader, search
from litgleaner.domain.errors import NotFound
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import RequestBody
from litgleaner.server.security import AGENT_KNOWLEDGE_PATH


class SearchInput(RequestBody):
    query: str = Field(min_length=1, max_length=500)


class ReadInput(RequestBody):
    paper_id: str = Field(min_length=1, max_length=200)
    page: int | None = Field(default=None, ge=1, le=100_001)
    offset: int = Field(default=0, ge=0)


_TOOLS = [
    {
        "name": "search_library",
        "description": "Find original paper excerpts and personal notes. Pages are one-based.",
        "inputSchema": SearchInput.model_json_schema(),
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "read_paper",
        "description": "Read paper metadata and up to 6000 characters of original text. "
        "Provide a one-based page to read that page, or continue with next_offset.",
        "inputSchema": ReadInput.model_json_schema(),
        "annotations": {"readOnlyHint": True},
    },
]


def _tool(ctx: Context, name: Any, arguments: Any) -> Any:
    if name == "search_library":
        query = SearchInput.model_validate(arguments).query
        search.refresh_documents(ctx)
        return [
            {**asdict(hit), "page": hit.page + 1 if hit.page is not None else None}
            for hit in ctx.store.search.find(query, 8)
        ]
    if name != "read_paper":
        raise ValueError("未知工具")
    input_ = ReadInput.model_validate(arguments)
    paper = reader.paper_view(ctx, input_.paper_id)
    document = reader.document_view(ctx, input_.paper_id)
    blocks = (
        block
        for block in (document.blocks if document else ())
        if input_.page is None or block.page + 1 == input_.page
    )
    text = "\n".join(f"[第 {block.page + 1} 页] {block.text}" for block in blocks)
    end = input_.offset + 6000
    return {
        "paper_id": paper.paper_id,
        "title": paper.title,
        "abstract": paper.abstract,
        "doi": paper.doi,
        "text": text[input_.offset : end],
        "next_offset": end if end < len(text) else None,
    }


def install_agent_knowledge(app: FastAPI, token: str) -> None:
    @app.api_route(AGENT_KNOWLEDGE_PATH, methods=["POST", "GET", "DELETE"])
    async def mcp(request: Request, ctx: Context) -> Response:
        supplied = request.headers.get("authorization", "").encode()
        if not hmac.compare_digest(supplied, f"Bearer {token}".encode()):
            return Response(status_code=401)
        if request.method != "POST":
            return Response(status_code=405, headers={"Allow": "POST"})
        try:
            message = await request.json()
        except ValueError:
            message = None
        if not isinstance(message, dict) or message.get("jsonrpc") != "2.0":
            return JSONResponse(
                {
                    "jsonrpc": "2.0",
                    "id": None,
                    "error": {"code": -32600, "message": "Invalid request"},
                },
                status_code=400,
            )
        if "id" not in message:
            return Response(status_code=202)
        return await _respond(ctx, message)


async def _respond(ctx: Context, message: dict[str, Any]) -> Response:
    reply = {"jsonrpc": "2.0", "id": message["id"]}
    method = message.get("method")
    params = message.get("params", {})
    if method == "initialize":
        result: Any = {
            "protocolVersion": "2025-06-18",
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "litgleaner", "version": "1"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": _TOOLS}
    elif method == "tools/call" and isinstance(params, dict):
        try:
            value = await run_in_threadpool(
                _tool, ctx, params.get("name"), params.get("arguments", {})
            )
            result = {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False)}]}
        except (NotFound, ValidationError, ValueError):
            result = {
                "isError": True,
                "content": [
                    {"type": "text", "text": "无法读取所请求的资料，请检查论文编号或检索参数。"}
                ],
            }
    else:
        return JSONResponse({**reply, "error": {"code": -32601, "message": "Unknown method"}})
    return JSONResponse({**reply, "result": result})
