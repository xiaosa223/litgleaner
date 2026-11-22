from dataclasses import replace

from ulid import ULID

from litgleaner.application.canvas_inputs import (
    EdgePatch,
    LayoutItem,
    NodeCreate,
    NodePatch,
    edit_edge,
    edit_node,
    layout_node,
    new_node,
)
from litgleaner.application.canvas_view import CanvasView, build_view, require_paper, verify_excerpt
from litgleaner.application.context import AppContext
from litgleaner.application.survey_plan import require_topic
from litgleaner.domain.canvas import (
    UNDIRECTED,
    Canvas,
    CanvasChange,
    CanvasEdge,
    CanvasNode,
    CanvasNoteRevision,
    CanvasSummary,
    EdgeType,
    StoredEdge,
    StoredNode,
    checks,
    validate_canvas_text,
)
from litgleaner.domain.errors import InvalidRequest, NotFound
from litgleaner.ports.canvas import CanvasRepo

_MAX_NODES = 1000
_MAX_EDGES = 3000


def _require_canvas(repo: CanvasRepo, canvas_id: str) -> Canvas:
    item = repo.get(canvas_id)
    if item is None:
        raise NotFound("画布不存在")
    return item


def _require_node(repo: CanvasRepo, node_id: str, *, deleted: bool = False) -> StoredNode:
    node = repo.get_node(node_id)
    if node is None or (node.deleted_at is not None) != deleted:
        raise NotFound("卡片不存在")
    _require_canvas(repo, node.canvas_id)
    return node


def _require_edge(repo: CanvasRepo, edge_id: str, *, deleted: bool = False) -> StoredEdge:
    edge = repo.get_edge(edge_id)
    if edge is None or (edge.deleted_at is not None) != deleted:
        raise NotFound("连线不存在")
    _require_canvas(repo, edge.canvas_id)
    return edge


def _clean_question(question: str) -> str:
    question = validate_canvas_text(question).strip()
    if not 1 <= len(question) <= 300:
        raise InvalidRequest("问题须为 1–300 个字符")
    return question


def _validate_goals(ctx: AppContext, topic_id: str, goal_ids: tuple[str, ...]) -> None:
    topic = require_topic(ctx, topic_id)
    unique = set(goal_ids)
    if len(unique) != len(goal_ids):
        raise InvalidRequest("关联目标不能重复")
    if len(goal_ids) > 20 or unique - {goal.id for goal in topic.goals}:
        raise InvalidRequest("关联目标须为该课题现有目标，最多 20 个")


def _change(
    repo: CanvasRepo,
    canvas_id: str,
    now: str,
    *,
    node: CanvasNode | None = None,
    edge: CanvasEdge | None = None,
    removed: tuple[str, ...] = (),
    restored: tuple[str, ...] = (),
) -> CanvasChange:
    repo.touch(canvas_id, now)
    return CanvasChange(
        checks(repo.nodes(canvas_id), repo.edges(canvas_id)), node, edge, removed, restored
    )


def list_canvases(ctx: AppContext, topic_id: str) -> tuple[CanvasSummary, ...]:
    require_topic(ctx, topic_id)
    return ctx.store.canvases.list_for_topic(topic_id)


def create(ctx: AppContext, topic_id: str, question: str, goal_ids: tuple[str, ...]) -> Canvas:
    with ctx.store.atomic():
        _validate_goals(ctx, topic_id, goal_ids)
        question = _clean_question(question)
        now = ctx.now_iso()
        item = Canvas(str(ULID()), topic_id, question, goal_ids, now, now)
        ctx.store.canvases.add(item)
        return item


def view(ctx: AppContext, canvas_id: str) -> CanvasView:
    repo = ctx.store.canvases
    with repo.read_snapshot():
        return build_view(ctx, _require_canvas(repo, canvas_id))


def update(
    ctx: AppContext, canvas_id: str, question: str | None, goal_ids: tuple[str, ...] | None
) -> Canvas:
    repo = ctx.store.canvases
    with ctx.store.atomic():
        item = _require_canvas(repo, canvas_id)
        if goal_ids is not None:
            _validate_goals(ctx, item.topic_id, goal_ids)
        if question is not None:
            question = _clean_question(question)
        item = replace(
            item,
            question=item.question if question is None else question,
            goal_ids=item.goal_ids if goal_ids is None else goal_ids,
            updated_at=ctx.now_iso(),
        )
        repo.update(item)
        return item


def delete(ctx: AppContext, canvas_id: str) -> None:
    repo = ctx.store.canvases
    with ctx.store.atomic():
        _require_canvas(repo, canvas_id)
        repo.delete(canvas_id, ctx.now_iso())


def _allow_node(node: CanvasNode, nodes: tuple[CanvasNode, ...]) -> None:
    if len(nodes) >= _MAX_NODES:
        raise InvalidRequest("每张画布最多 1000 张卡片")
    if node.kind == "paper" and any(
        other.kind == "paper" and other.paper_id == node.paper_id for other in nodes
    ):
        raise InvalidRequest("该论文已放上画布")


def add_node(ctx: AppContext, canvas_id: str, body: NodeCreate) -> CanvasChange:
    repo = ctx.store.canvases
    now = ctx.now_iso()
    node = new_node(canvas_id, str(ULID()), now, ctx.today().isoformat(), body)
    if node.kind == "excerpt":
        _require_canvas(repo, canvas_id)
        verify_excerpt(ctx, node)
    with ctx.store.atomic():
        _require_canvas(repo, canvas_id)
        if node.paper_id is not None:
            require_paper(ctx, node.paper_id)
        now = ctx.now_iso()
        node = replace(
            node,
            created_at=now,
            updated_at=now,
            decided_at=ctx.today().isoformat() if node.tag == "conclusion" else None,
        )
        _allow_node(node, repo.nodes(canvas_id))
        repo.save_node(node, new=True)
        _record_revision(repo, node, now)
        return _change(repo, canvas_id, now, node=node)


def _record_revision(repo: CanvasRepo, node: CanvasNode, now: str) -> None:
    if node.kind == "note" and node.text is not None and node.tag is not None:
        repo.add_revision(CanvasNoteRevision(str(ULID()), node.id, node.text, node.tag, now))


def update_node(ctx: AppContext, node_id: str, fields: NodePatch) -> CanvasChange:
    repo = ctx.store.canvases
    with ctx.store.atomic():
        node = _require_node(repo, node_id)
        now = ctx.now_iso()
        updated = edit_node(node, fields, now, ctx.today().isoformat())
        repo.save_node(updated)
        if (updated.text, updated.tag) != (node.text, node.tag):
            _record_revision(repo, updated, now)
        return _change(repo, node.canvas_id, now, node=updated)


def delete_node(ctx: AppContext, node_id: str) -> CanvasChange:
    repo = ctx.store.canvases
    with ctx.store.atomic():
        node = _require_node(repo, node_id)
        now, token = ctx.now_iso(), str(ULID())
        repo.delete_node(node.id, now, token)
        repo.delete_incident_edges(node.canvas_id, node.id, now, token)
        removed = tuple(edge.id for edge in repo.cascaded_edges(node.canvas_id, token))
        return _change(repo, node.canvas_id, now, removed=removed)


def restore_node(ctx: AppContext, node_id: str) -> CanvasChange:
    repo = ctx.store.canvases
    with ctx.store.atomic():
        node = _require_node(repo, node_id, deleted=True)
        nodes = repo.nodes(node.canvas_id)
        _allow_node(node, nodes)
        endpoints = {item.id: item for item in (*nodes, node)}
        restored = _restorable_edges(repo, node, endpoints)
        if restored:
            _allow_edge_count(len(repo.edges(node.canvas_id)) + len(restored))
        now = ctx.now_iso()
        repo.restore_node(node_id, now)
        repo.restore_edges(restored, now)
        restored_node = replace(node, updated_at=now, deleted_at=None, deleted_with=None)
        return _change(repo, node.canvas_id, now, node=restored_node, restored=restored)


def _restorable_edges(
    repo: CanvasRepo, node: CanvasNode, endpoints: dict[str, CanvasNode]
) -> tuple[str, ...]:
    restored = []
    for edge in repo.deleted_incident_edges(node.canvas_id, node.id):
        source, target = endpoints.get(edge.source_id), endpoints.get(edge.target_id)
        if source is not None and target is not None:
            _validate_edge_kinds(source, target)
            restored.append(edge.id)
    return tuple(restored)


def save_layout(ctx: AppContext, canvas_id: str, items: tuple[LayoutItem, ...]) -> None:
    repo = ctx.store.canvases
    with ctx.store.atomic():
        _require_canvas(repo, canvas_id)
        nodes = {node.id: node for node in repo.nodes(canvas_id)}
        ids = {item["id"] for item in items}
        if ids - nodes.keys():
            raise NotFound("布局中的卡片不存在于该画布")
        if len(ids) != len(items):
            raise InvalidRequest("布局中有重复卡片")
        now = ctx.now_iso()
        for item in items:
            repo.save_node(layout_node(nodes[item["id"]], item, now))
        repo.touch(canvas_id, now)


def _allow_edge_count(count: int) -> None:
    if count > _MAX_EDGES:
        raise InvalidRequest("每张画布最多 3000 条连线")


def _validate_edge_kinds(source: CanvasNode, target: CanvasNode) -> None:
    if source.kind == "frame" or target.kind == "frame":
        raise InvalidRequest("区域不能作为连线端点")


def _edge_endpoint(repo: CanvasRepo, canvas_id: str, node_id: str) -> CanvasNode:
    node = repo.get_node(node_id)
    if node is None or node.deleted_at is not None or node.canvas_id != canvas_id:
        raise NotFound("连线端点不存在于该画布")
    return node


def _validate_endpoints(repo: CanvasRepo, edge: CanvasEdge) -> None:
    if edge.source_id == edge.target_id:
        raise InvalidRequest("卡片不能连接自身")
    source = _edge_endpoint(repo, edge.canvas_id, edge.source_id)
    target = _edge_endpoint(repo, edge.canvas_id, edge.target_id)
    _validate_edge_kinds(source, target)


def _reject_duplicate(edge: CanvasEdge, edges: tuple[CanvasEdge, ...]) -> None:
    for other in edges:
        if other.id == edge.id:
            continue
        same = (edge.source_id, edge.target_id) == (other.source_id, other.target_id)
        reverse = (edge.source_id, edge.target_id) == (other.target_id, other.source_id)
        if same or (reverse and (edge.type in UNDIRECTED or other.type in UNDIRECTED)):
            raise InvalidRequest("这两张卡片之间已有重复连线")


def add_edge(
    ctx: AppContext,
    canvas_id: str,
    source_id: str,
    target_id: str,
    edge_type: EdgeType,
    *,
    reason: str | None,
) -> CanvasChange:
    if reason is not None:
        validate_canvas_text(reason)
    repo = ctx.store.canvases
    with ctx.store.atomic():
        _require_canvas(repo, canvas_id)
        now = ctx.now_iso()
        edge = CanvasEdge(str(ULID()), canvas_id, source_id, target_id, edge_type, now, now, reason)
        _validate_endpoints(repo, edge)
        edges = repo.edges(canvas_id)
        _allow_edge_count(len(edges) + 1)
        _reject_duplicate(edge, edges)
        repo.save_edge(edge, new=True)
        return _change(repo, canvas_id, now, edge=edge)


def update_edge(ctx: AppContext, edge_id: str, fields: EdgePatch) -> CanvasChange:
    repo = ctx.store.canvases
    with ctx.store.atomic():
        edge = _require_edge(repo, edge_id)
        now = ctx.now_iso()
        updated = edit_edge(edge, fields, now)
        _reject_duplicate(updated, repo.edges(edge.canvas_id))
        repo.save_edge(updated)
        return _change(repo, edge.canvas_id, now, edge=updated)


def delete_edge(ctx: AppContext, edge_id: str) -> CanvasChange:
    repo = ctx.store.canvases
    with ctx.store.atomic():
        edge = _require_edge(repo, edge_id)
        now = ctx.now_iso()
        repo.delete_edge(edge_id, now)
        return _change(repo, edge.canvas_id, now, removed=(edge_id,))


def restore_edge(ctx: AppContext, edge_id: str) -> CanvasChange:
    repo = ctx.store.canvases
    with ctx.store.atomic():
        edge = _require_edge(repo, edge_id, deleted=True)
        _validate_endpoints(repo, edge)
        edges = repo.edges(edge.canvas_id)
        _allow_edge_count(len(edges) + 1)
        _reject_duplicate(edge, edges)
        now = ctx.now_iso()
        restored = replace(edge, updated_at=now, deleted_at=None, deleted_with=None)
        repo.restore_edges((edge_id,), now)
        return _change(repo, edge.canvas_id, now, edge=restored, restored=(edge_id,))
