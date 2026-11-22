from dataclasses import replace
from typing import NotRequired, TypedDict

from litgleaner.domain.canvas import (
    DIRECTED,
    CanvasEdge,
    CanvasNode,
    EdgeType,
    ExcerptSource,
    NodeKind,
    NoteTag,
    validate_canvas_text,
)
from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.reading import BBox


class GeometryPatch(TypedDict, total=False):
    x: float | None
    y: float | None
    w: float | None
    h: float | None


class LayoutItem(TypedDict):
    id: str
    x: float
    y: float
    w: NotRequired[float | None]
    h: NotRequired[float | None]


class NodePatch(GeometryPatch, total=False):
    label: str | None
    text: str | None
    tag: NoteTag | None
    resolved: bool | None
    change_mind: str | None
    name: str | None


class NodeCreate(TypedDict):
    kind: NodeKind
    x: float
    y: float
    w: NotRequired[float | None]
    h: NotRequired[float | None]
    paper_id: NotRequired[str | None]
    label: NotRequired[str | None]
    quote: NotRequired[str | None]
    page: NotRequired[int | None]
    bbox: NotRequired[BBox | None]
    excerpt_source: NotRequired[ExcerptSource | None]
    text: NotRequired[str | None]
    tag: NotRequired[NoteTag | None]
    name: NotRequired[str | None]


class EdgePatch(TypedDict, total=False):
    type: EdgeType | None
    reason: str | None
    answered: bool | None
    flip: bool | None


_GEOMETRY = frozenset({"x", "y", "w", "h"})
_KIND_FIELDS: dict[NodeKind, frozenset[str]] = {
    "paper": frozenset({"paper_id", "label"}),
    "excerpt": frozenset({"paper_id", "quote", "page", "bbox", "excerpt_source"}),
    "note": frozenset({"text", "tag", "resolved", "change_mind"}),
    "frame": frozenset({"name"}),
}


def _validate_fields(kind: NodeKind, fields: set[str]) -> None:
    if invalid := fields - _GEOMETRY - _KIND_FIELDS[kind]:
        raise InvalidRequest(f"该卡片不支持字段：{', '.join(sorted(invalid))}")


def _validate_node(node: CanvasNode) -> CanvasNode:
    if any(size is not None and not 0 < size <= 100_000 for size in (node.w, node.h)):
        raise InvalidRequest("卡片的宽和高须大于 0 且不超过 100000")
    for value in (node.label, node.quote, node.text, node.change_mind, node.name):
        if value is not None:
            validate_canvas_text(value)
    if node.change_mind is not None and len(node.change_mind) > 1000:
        raise InvalidRequest("判断变化原因不能超过 1000 个字符")
    if node.kind in {"paper", "excerpt"} and not node.paper_id:
        raise InvalidRequest("请指定论文")
    if node.kind == "excerpt":
        if not node.quote or node.excerpt_source is None:
            raise InvalidRequest("摘句须提供原文和来源")
        if node.excerpt_source == "fulltext" and node.page is None:
            raise InvalidRequest("全文摘句须提供页码")
    if node.kind == "note" and (node.text is None or node.tag is None):
        raise InvalidRequest("想法须提供文字和种类")
    if node.kind == "frame":
        if node.name is None or not node.name.strip():
            raise InvalidRequest("区域须提供名称")
        if node.w is None or node.h is None or min(node.w, node.h) < 40:
            raise InvalidRequest("区域的宽和高须至少为 40")
    return node


def new_node(canvas_id: str, node_id: str, now: str, today: str, fields: NodeCreate) -> CanvasNode:
    kind = fields["kind"]
    _validate_fields(kind, set(fields) - {"kind"})
    note_text = fields.get("text", "") if kind == "note" else None
    tag = fields.get("tag", "idea") if kind == "note" else None
    return _validate_node(
        CanvasNode(
            id=node_id,
            canvas_id=canvas_id,
            kind=kind,
            created_at=now,
            updated_at=now,
            x=fields["x"],
            y=fields["y"],
            w=fields.get("w"),
            h=fields.get("h"),
            paper_id=fields.get("paper_id"),
            label=fields.get("label"),
            quote=fields.get("quote"),
            page=fields.get("page"),
            bbox=fields.get("bbox"),
            excerpt_source=fields.get("excerpt_source"),
            text=note_text,
            tag=tag,
            decided_at=today if tag == "conclusion" else None,
            name=fields.get("name"),
        )
    )


def edit_node(node: CanvasNode, fields: NodePatch, now: str, today: str) -> CanvasNode:
    _validate_fields(node.kind, set(fields))
    x, y = fields.get("x", node.x), fields.get("y", node.y)
    resolved = fields.get("resolved", node.resolved)
    if x is None or y is None or resolved is None:
        raise InvalidRequest("坐标和回答状态不能为空")
    tag = fields.get("tag", node.tag)
    decided_at = node.decided_at
    if tag == "conclusion" and decided_at is None:
        decided_at = today
    return _validate_node(
        replace(
            node,
            x=x,
            y=y,
            w=fields.get("w", node.w),
            h=fields.get("h", node.h),
            label=fields.get("label", node.label),
            text=fields.get("text", node.text),
            tag=tag,
            resolved=resolved,
            change_mind=fields.get("change_mind", node.change_mind),
            name=fields.get("name", node.name),
            updated_at=now,
            decided_at=decided_at,
        )
    )


def layout_node(node: CanvasNode, item: LayoutItem, now: str) -> CanvasNode:
    return _validate_node(
        replace(
            node,
            x=item["x"],
            y=item["y"],
            w=item.get("w", node.w),
            h=item.get("h", node.h),
            updated_at=now,
        )
    )


def edit_edge(edge: CanvasEdge, fields: EdgePatch, now: str) -> CanvasEdge:
    edge_type = fields.get("type", edge.type)
    flip = fields.get("flip", False)
    answered = fields.get("answered", edge.answered)
    if edge_type is None or flip is None or answered is None:
        raise InvalidRequest("关系种类、反转操作和回应状态不能为空")
    if flip and edge_type not in DIRECTED:
        raise InvalidRequest("无向连线不能反转")
    if "answered" in fields and edge_type != "rebut":
        raise InvalidRequest("只有反驳可以标记回应状态")
    source_id, target_id = edge.source_id, edge.target_id
    if flip:
        source_id, target_id = target_id, source_id
    reason = fields.get("reason", edge.reason)
    if reason is not None:
        validate_canvas_text(reason)
    return replace(
        edge,
        type=edge_type,
        source_id=source_id,
        target_id=target_id,
        reason=reason,
        answered=edge_type == "rebut" and answered,
        updated_at=now,
    )
