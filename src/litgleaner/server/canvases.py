from typing import Annotated, cast

from fastapi import FastAPI, Path
from pydantic import AfterValidator, Field, StringConstraints, model_validator

from litgleaner.application import canvas
from litgleaner.application.canvas_inputs import EdgePatch, LayoutItem, NodeCreate, NodePatch
from litgleaner.application.canvas_view import CanvasView
from litgleaner.domain.canvas import (
    Canvas,
    CanvasChange,
    CanvasSummary,
    EdgeType,
    ExcerptSource,
    NodeKind,
    NoteTag,
    validate_canvas_text,
)
from litgleaner.domain.errors import InvalidRequest
from litgleaner.server.runtime import Context
from litgleaner.server.schemas import RequestBody

_Position = Annotated[float, Field(strict=True, allow_inf_nan=False, ge=-1e6, le=1e6)]
_Size = Annotated[float, Field(strict=True, allow_inf_nan=False, gt=0, le=1e5)]
_BoxCoordinate = Annotated[int, Field(strict=True, ge=0, le=1000)]
_Box = tuple[_BoxCoordinate, _BoxCoordinate, _BoxCoordinate, _BoxCoordinate]
_Text = Annotated[str, AfterValidator(validate_canvas_text)]
_Id = Annotated[str, Field(max_length=200)]
_PathId = Annotated[str, Path(max_length=200)]
_Question = Annotated[_Text, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
_GoalIds = Annotated[tuple[_Id, ...], Field(max_length=20)]
_Label = Annotated[_Text, Field(max_length=40)]
_NoteText = Annotated[_Text, Field(max_length=4000)]
_Name = Annotated[_Text, Field(min_length=1, max_length=60)]
_Reason = Annotated[_Text, Field(max_length=300)]
_Quote = Annotated[_Text, Field(min_length=1, max_length=2000)]
_ChangeMind = Annotated[_Text, Field(max_length=1000)]
_Bool = Annotated[bool, Field(strict=True)]


class CanvasCreateBody(RequestBody):
    question: _Question
    goal_ids: _GoalIds = ()


class CanvasPatchBody(RequestBody):
    question: _Question | None = None
    goal_ids: _GoalIds | None = None

    @model_validator(mode="after")
    def reject_null_fields(self) -> "CanvasPatchBody":
        if any(getattr(self, name) is None for name in self.model_fields_set):
            raise InvalidRequest("问题和关联目标不能为空值")
        return self


class _Geometry(RequestBody):
    w: _Size | None = None
    h: _Size | None = None


class NodeCreateBody(_Geometry):
    kind: NodeKind
    x: _Position
    y: _Position
    paper_id: _Id | None = None
    label: _Label | None = None
    quote: _Quote | None = None
    page: int | None = Field(default=None, ge=0, le=2**63 - 1, strict=True)
    bbox: _Box | None = None
    excerpt_source: ExcerptSource | None = None
    text: _NoteText | None = None
    tag: NoteTag | None = None
    name: _Name | None = None


class NodePatchBody(_Geometry):
    x: _Position | None = None
    y: _Position | None = None
    label: _Label | None = None
    text: _NoteText | None = None
    tag: NoteTag | None = None
    resolved: _Bool | None = None
    change_mind: _ChangeMind | None = None
    name: _Name | None = None


class LayoutItemBody(_Geometry):
    id: _Id
    x: _Position
    y: _Position


class LayoutBody(RequestBody):
    items: tuple[LayoutItemBody, ...] = Field(max_length=500)


class EdgeCreateBody(RequestBody):
    source_id: _Id
    target_id: _Id
    type: EdgeType
    reason: _Reason | None = None


class EdgePatchBody(RequestBody):
    type: EdgeType | None = None
    reason: _Reason | None = None
    answered: _Bool | None = None
    flip: _Bool | None = None


def _install_node_routes(app: FastAPI) -> None:
    @app.post("/api/canvases/{id}/nodes", status_code=201)
    def add_node(ctx: Context, id: _PathId, body: NodeCreateBody) -> CanvasChange:
        return canvas.add_node(ctx, id, cast(NodeCreate, body.model_dump(exclude_unset=True)))

    @app.patch("/api/canvas-nodes/{id}")
    def update_node(ctx: Context, id: _PathId, body: NodePatchBody) -> CanvasChange:
        return canvas.update_node(ctx, id, cast(NodePatch, body.model_dump(exclude_unset=True)))

    @app.delete("/api/canvas-nodes/{id}")
    def delete_node(ctx: Context, id: _PathId) -> CanvasChange:
        return canvas.delete_node(ctx, id)

    @app.post("/api/canvas-nodes/{id}/restore")
    def restore_node(ctx: Context, id: _PathId) -> CanvasChange:
        return canvas.restore_node(ctx, id)

    @app.put("/api/canvases/{id}/layout", status_code=204)
    def layout(ctx: Context, id: _PathId, body: LayoutBody) -> None:
        items = tuple(cast(LayoutItem, item.model_dump(exclude_unset=True)) for item in body.items)
        canvas.save_layout(ctx, id, items)


def _install_edge_routes(app: FastAPI) -> None:
    @app.post("/api/canvases/{id}/edges", status_code=201)
    def add_edge(ctx: Context, id: _PathId, body: EdgeCreateBody) -> CanvasChange:
        return canvas.add_edge(
            ctx, id, body.source_id, body.target_id, body.type, reason=body.reason
        )

    @app.patch("/api/canvas-edges/{id}")
    def update_edge(ctx: Context, id: _PathId, body: EdgePatchBody) -> CanvasChange:
        return canvas.update_edge(ctx, id, cast(EdgePatch, body.model_dump(exclude_unset=True)))

    @app.delete("/api/canvas-edges/{id}")
    def delete_edge(ctx: Context, id: _PathId) -> CanvasChange:
        return canvas.delete_edge(ctx, id)

    @app.post("/api/canvas-edges/{id}/restore")
    def restore_edge(ctx: Context, id: _PathId) -> CanvasChange:
        return canvas.restore_edge(ctx, id)


def install_canvas_routes(app: FastAPI) -> None:
    @app.get("/api/topics/{topic_id}/canvases")
    def list_canvases(ctx: Context, topic_id: _PathId) -> tuple[CanvasSummary, ...]:
        return canvas.list_canvases(ctx, topic_id)

    @app.post("/api/topics/{topic_id}/canvases", status_code=201)
    def create(ctx: Context, topic_id: _PathId, body: CanvasCreateBody) -> Canvas:
        return canvas.create(ctx, topic_id, body.question, body.goal_ids)

    @app.get("/api/canvases/{id}")
    def view(ctx: Context, id: _PathId) -> CanvasView:
        return canvas.view(ctx, id)

    @app.patch("/api/canvases/{id}")
    def update(ctx: Context, id: _PathId, body: CanvasPatchBody) -> Canvas:
        return canvas.update(ctx, id, body.question, body.goal_ids)

    @app.delete("/api/canvases/{id}", status_code=204)
    def delete(ctx: Context, id: _PathId) -> None:
        canvas.delete(ctx, id)

    _install_node_routes(app)
    _install_edge_routes(app)
