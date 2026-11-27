"""画布上下文独立于带论文身份的引用来源，按实际发送记录复核。"""

import json
from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from litgleaner.application import qa_canvas_excerpts
from litgleaner.application.stale_inputs import StaleInputs
from litgleaner.domain.errors import NotFound
from litgleaner.domain.evidence import clean_untrusted
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.qa import Question


def paper_ids(basis: StaleInputs, canvas_id: str) -> frozenset[str]:
    return frozenset(
        node.paper_id
        for node in basis.snapshot.canvas_nodes
        if node.canvas_id == canvas_id
        and node.kind in {"paper", "excerpt"}
        and node.paper_id is not None
        and node.paper_id in basis.papers
    )


def in_scope(basis: StaleInputs, question: Question, paper_id: str) -> bool:
    if question.canvas_id is not None:
        return paper_id in paper_ids(basis, question.canvas_id)
    return paper_id in basis.papers and (
        paper_id == question.paper_id or paper_id in basis.snapshot.library_paper_ids
    )


def scope(basis: StaleInputs, question: Question) -> dict[str, Any] | None:
    if question.canvas_id is None:
        return None
    canvas = next((row for row in basis.snapshot.canvases if row.id == question.canvas_id), None)
    if canvas is None:
        raise NotFound("画布不存在或已删除")
    return {"id": canvas.id, "question": canvas.question}


def records(basis: StaleInputs, canvas_id: str) -> list[dict[str, Any]]:
    result = []
    for node in basis.snapshot.canvas_nodes:
        if node.canvas_id != canvas_id or node.kind != "note" or not (node.text or "").strip():
            continue
        text = node.text or ""
        if node.change_mind is not None:
            text += "\n" + node.change_mind
        result.append(_record("node:" + node.id, canvas_id, text, asdict(node)))
    for edge in basis.snapshot.canvas_edges:
        if edge.canvas_id == canvas_id and (edge.reason or "").strip():
            result.append(_record("edge:" + edge.id, canvas_id, edge.reason or "", asdict(edge)))
    return sorted(result, key=lambda item: item["id"])


def _record(id_: str, canvas_id: str, text: str, record: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "id": id_,
        "canvas_id": canvas_id,
        "authorship": "user",
        "label": "[你写的]",
        "text": text,
        "version": stable_hash(record),
    }


def check(
    basis: StaleInputs, question: Question, manifest: Mapping[str, Any], inputs: Mapping[str, Any]
) -> tuple[str, ...]:
    if question.canvas_id is None:
        return (
            ("非画布问题不能携带画布上下文",)
            if (
                manifest.get("canvas") is not None
                or manifest.get("canvas_notes")
                or inputs.get("canvas") is not None
                or inputs.get("canvas_notes")
                or manifest.get("canvas_excerpts")
                or inputs.get("canvas_excerpts")
            )
            else ()
        )
    try:
        current_scope = scope(basis, question)
    except NotFound:
        return ("问答画布已删除",)
    selected = manifest.get("canvas_notes")
    if not isinstance(selected, list) or manifest.get("canvas") != current_scope:
        return ("问答画布身份、标题或冻结用户文字已变化",)
    current = {row["id"]: row for row in records(basis, question.canvas_id)}
    if any(not isinstance(row, dict) or current.get(row.get("id")) != row for row in selected):
        return ("问答已发送画布用户文字已编辑或删除",)
    if not qa_canvas_excerpts.check(basis, manifest, question.canvas_id):
        return ("问答已发送画布摘要摘句已变化或无法核验",)
    expected = {
        "canvas": current_scope,
        "canvas_notes": selected,
        "canvas_excerpts": manifest["canvas_excerpts"],
    }
    clean = json.loads(clean_untrusted(json.dumps(expected, ensure_ascii=False)))
    return (
        ("问答画布冻结记录与实际消息不一致",)
        if any(inputs.get(key) != value for key, value in clean.items())
        else ()
    )


def state(basis: StaleInputs, manifest: Mapping[str, Any]) -> dict[str, Any] | None:
    frozen = manifest.get("canvas")
    if not isinstance(frozen, Mapping):
        return None
    canvas_id = str(frozen.get("id"))
    selected = {row.get("id") for row in manifest.get("canvas_notes", ())}
    return {
        "canvas": [
            {"id": row.id, "question": row.question}
            for row in basis.snapshot.canvases
            if row.id == canvas_id
        ],
        "papers": sorted(paper_ids(basis, canvas_id) & set(manifest.get("papers", {}))),
        "notes": [row for row in records(basis, canvas_id) if row["id"] in selected],
        "excerpts": qa_canvas_excerpts.state(basis, manifest, canvas_id),
    }
