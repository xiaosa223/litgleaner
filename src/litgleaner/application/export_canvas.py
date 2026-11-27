"""研究台面导出为连线大纲和完整结构；只导出，不读回。"""

import json
from collections import defaultdict
from dataclasses import asdict
from hashlib import sha256
from typing import Any

from litgleaner.application.export_format import label, literal, page_label
from litgleaner.domain.canvas import UNDIRECTED, CanvasEdge, CanvasNode
from litgleaner.domain.export import ExportFile, export_name
from litgleaner.ports.export import ExportCanvas

_RELATIONS = {
    "support": "支持",
    "rebut": "反驳",
    "cause": "导致",
    "premise": "前提",
    "example": "举例",
    "contrast": "对比",
    "related": "相关",
}
_TAGS = {"idea": "想法", "question": "疑问", "gap": "空白", "conclusion": "结论"}
_KINDS = {"paper": "论文", "excerpt": "摘句", "note": "想法", "frame": "区域"}


def _anchor(identifier: str) -> str:
    return "node-" + sha256(identifier.encode("utf-8")).hexdigest()


def _heading(node: CanvasNode) -> str:
    return label(node.label or node.name or node.text or node.quote or node.paper_id or node.id)


def _node_link(identifier: str, nodes: dict[str, CanvasNode]) -> str:
    title = _heading(nodes[identifier]) if identifier in nodes else label(identifier)
    return f"[{title}](#{_anchor(identifier)})"


def _tag(value: str | None) -> str:
    return f"{_TAGS[value]} ({value})" if value is not None else "未记录"


def _node_text(node: CanvasNode) -> list[str]:
    sections: list[str] = []
    if node.paper_id is not None:
        path = export_name("papers", node.paper_id)
        sections.append(f"来源论文：[{label(node.paper_id)}](../{path})")
    if node.kind == "excerpt":
        source = "摘要原文" if node.excerpt_source == "abstract" else "全文原文"
        sections += [f"[作者原文] {source} · {page_label(node.page)}", literal(node.quote or "")]
    elif node.kind == "note":
        sections += [
            f"[你写的] {_tag(node.tag)} · 已回答：{'是' if node.resolved else '否'}",
            literal(node.text or ""),
        ]
        if node.change_mind:
            sections += ["[你写的] 什么会让我改主意", literal(node.change_mind)]
        if node.decided_at:
            sections.append(f"定下日期：{label(node.decided_at)}")
    elif node.kind in {"paper", "frame"}:
        sections += [
            "[你写的] " + ("论文短名" if node.kind == "paper" else "区域名称"),
            literal(node.label or "" if node.kind == "paper" else node.name or ""),
        ]
    return sections


def _edge_text(edge: CanvasEdge, nodes: dict[str, CanvasNode]) -> list[str]:
    arrow = "↔" if edge.type in UNDIRECTED else "→"
    lines = [
        f"  - {_node_link(edge.source_id, nodes)} —{_RELATIONS[edge.type]} ({edge.type})"
        f"{arrow} {_node_link(edge.target_id, nodes)} · [你写的] 连线",
    ]
    if edge.type == "rebut":
        lines.append(f"    已回应：{'是' if edge.answered else '否'}")
    if edge.reason is not None:
        lines.append(
            "    [你写的] 连线理由\n\n"
            + "\n".join("    " + line for line in literal(edge.reason).splitlines())
        )
    return lines


def _outline(item: ExportCanvas) -> list[str]:
    nodes = {node.id: node for node in item.nodes}
    outgoing: dict[str, list[CanvasEdge]] = defaultdict(list)
    for edge in item.edges:
        outgoing[edge.source_id].append(edge)
    lines = [
        "## 连线大纲",
        "按起点列出连线；→ 表示有向关系，↔ 表示无向关系。循环和共享依据保留链接，不重复展开。",
    ]
    for node in item.nodes:
        lines.append(f"- {_node_link(node.id, nodes)} · {_KINDS[node.kind]}")
        for edge in outgoing.pop(node.id, ()):
            lines.extend(_edge_text(edge, nodes))
    for edges in outgoing.values():
        for edge in edges:
            lines.extend(_edge_text(edge, nodes))
    return lines


def markdown(item: ExportCanvas) -> str:
    lines = [f"# [你写的] {label(item.canvas.question)}", *_outline(item), "## 卡片"]
    nodes = {node.id: node for node in item.nodes}
    for node in item.nodes:
        lines += [
            f'<a id="{_anchor(node.id)}"></a>',
            f"### {_heading(node)}",
            f"类型：{_KINDS[node.kind]} ({node.kind}) · ID：{label(node.id)}",
            *_node_text(node),
        ]
    lines += ["## 修订记录"]
    for revision in item.revisions:
        lines += [
            f"- {_node_link(revision.node_id, nodes)} · {label(revision.created_at)}"
            f" · [你写的] {_tag(revision.tag)} · ID：{label(revision.id)}",
            literal(revision.text),
        ]
    return "\n\n".join(lines) + "\n"


def structured(item: ExportCanvas) -> dict[str, Any]:
    return {
        "canvas": asdict(item.canvas),
        "nodes": [asdict(node) for node in item.nodes],
        "edges": [asdict(edge) for edge in item.edges],
        "note_revisions": [asdict(revision) for revision in item.revisions],
    }


def files(item: ExportCanvas) -> tuple[ExportFile, ExportFile]:
    identifier = item.canvas.id
    return (
        ExportFile(export_name("canvases", identifier), markdown(item).encode("utf-8")),
        ExportFile(
            export_name("canvases", identifier, "json"),
            (json.dumps(structured(item), ensure_ascii=False, indent=2) + "\n").encode("utf-8"),
        ),
    )
