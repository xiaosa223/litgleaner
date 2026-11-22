from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.reading import BBox

NodeKind = Literal["paper", "excerpt", "note", "frame"]
NoteTag = Literal["idea", "question", "gap", "conclusion"]
ExcerptSource = Literal["abstract", "fulltext"]
EdgeType = Literal["support", "rebut", "cause", "premise", "example", "contrast", "related"]
DIRECTED: frozenset[EdgeType] = frozenset({"support", "rebut", "cause", "premise", "example"})
UNDIRECTED: frozenset[EdgeType] = frozenset({"contrast", "related"})
_SUPPORTING = DIRECTED - {"rebut"}


def validate_canvas_text(value: str) -> str:
    if "\x00" in value:
        raise InvalidRequest("文本不能包含 NUL 字符")
    return value


@dataclass(frozen=True)
class Canvas:
    id: str
    topic_id: str
    question: str
    goal_ids: tuple[str, ...]
    created_at: str
    updated_at: str


@dataclass(frozen=True)
class CanvasSummary(Canvas):
    papers: int
    notes: int
    edges: int


@dataclass(frozen=True)
class CanvasNode:
    id: str
    canvas_id: str
    kind: NodeKind
    x: float
    y: float
    created_at: str
    updated_at: str
    w: float | None = None
    h: float | None = None
    paper_id: str | None = None
    label: str | None = None
    quote: str | None = None
    page: int | None = None
    bbox: BBox | None = None
    excerpt_source: ExcerptSource | None = None
    text: str | None = None
    tag: NoteTag | None = None
    resolved: bool = False
    change_mind: str | None = None
    decided_at: str | None = None
    name: str | None = None


@dataclass(frozen=True)
class CanvasEdge:
    id: str
    canvas_id: str
    source_id: str
    target_id: str
    type: EdgeType
    created_at: str
    updated_at: str
    reason: str | None = None
    answered: bool = False


@dataclass(frozen=True)
class StoredNode(CanvasNode):
    deleted_at: str | None = None
    deleted_with: str | None = None


@dataclass(frozen=True)
class StoredEdge(CanvasEdge):
    deleted_at: str | None = None
    deleted_with: str | None = None


@dataclass(frozen=True)
class CanvasNoteRevision:
    id: str
    node_id: str
    text: str
    tag: NoteTag
    created_at: str


@dataclass(frozen=True)
class CanvasChecks:
    ungrounded_conclusions: tuple[str, ...]
    unanswered_rebuttals: tuple[str, ...]
    open_questions: tuple[str, ...]
    lonely_notes: tuple[str, ...]


@dataclass(frozen=True)
class CanvasChange:
    checks: CanvasChecks
    node: CanvasNode | None = None
    edge: CanvasEdge | None = None
    removed_edge_ids: tuple[str, ...] = ()
    restored_edge_ids: tuple[str, ...] = ()


def _grounded(nodes: Iterable[CanvasNode], edges: Iterable[CanvasEdge]) -> set[str]:
    downstream: dict[str, list[str]] = defaultdict(list)
    for edge in edges:
        if edge.type in _SUPPORTING or edge.type == "related":
            downstream[edge.source_id].append(edge.target_id)
        if edge.type == "related":
            downstream[edge.target_id].append(edge.source_id)
    reached = {node.id for node in nodes if node.kind in {"paper", "excerpt"}}
    queue = deque(reached)
    while queue:
        for target in downstream[queue.popleft()]:
            if target not in reached:
                reached.add(target)
                queue.append(target)
    return reached


def checks(nodes: Iterable[CanvasNode], edges: Iterable[CanvasEdge]) -> CanvasChecks:
    active = {
        node.id: node for node in nodes if not isinstance(node, StoredNode) or not node.deleted_at
    }
    links = sorted(
        (
            edge
            for edge in edges
            if (not isinstance(edge, StoredEdge) or not edge.deleted_at)
            and edge.source_id in active
            and edge.target_id in active
        ),
        key=lambda edge: (edge.created_at, edge.id),
    )
    notes = sorted(
        (node for node in active.values() if node.kind == "note"),
        key=lambda node: (node.created_at, node.id),
    )
    grounded = _grounded(active.values(), links)
    connected = {endpoint for edge in links for endpoint in (edge.source_id, edge.target_id)}
    return CanvasChecks(
        tuple(n.id for n in notes if n.tag == "conclusion" and n.id not in grounded),
        tuple(e.id for e in links if e.type == "rebut" and not e.answered),
        tuple(n.id for n in notes if n.tag == "question" and not n.resolved),
        tuple(n.id for n in notes if n.id not in connected),
    )
