from contextlib import AbstractContextManager
from dataclasses import asdict
from typing import Any

from sqlalchemy import ColumnElement, Row, Table, func, or_, select

from litgleaner.domain.canvas import (
    Canvas,
    CanvasEdge,
    CanvasNode,
    CanvasNoteRevision,
    CanvasSummary,
    StoredEdge,
    StoredNode,
)
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import (
    canvas,
    canvas_edge,
    canvas_node,
    canvas_note_revision,
    citation,
)


def _canvas_values(row: Row[Any]) -> dict[str, Any]:
    fields = dict(row._mapping)
    del fields["deleted_at"]
    fields["goal_ids"] = tuple(fields["goal_ids"])
    return fields


def _node_values(row: Row[Any]) -> dict[str, Any]:
    fields = dict(row._mapping)
    if fields["bbox"] is not None:
        fields["bbox"] = tuple(fields["bbox"])
    return fields


def _active_values(fields: dict[str, Any]) -> dict[str, Any]:
    return {
        key: value for key, value in fields.items() if key not in {"deleted_at", "deleted_with"}
    }


def _active_count(table: Table, *conditions: ColumnElement[bool]) -> ColumnElement[int]:
    return (
        select(func.count())
        .select_from(table)
        .where(table.c.canvas_id == canvas.c.id, table.c.deleted_at.is_(None), *conditions)
        .scalar_subquery()
    )


class SqlCanvasRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    @property
    def _canvas_rows(self) -> ColumnElement[bool]:
        return canvas.c.deleted_at.is_(None)

    def read_snapshot(self) -> AbstractContextManager[None]:
        return self._db.read_snapshot()

    def list_for_topic(self, topic_id: str) -> tuple[CanvasSummary, ...]:
        rows = self._db.fetch(
            select(
                canvas,
                _active_count(canvas_node, canvas_node.c.kind == "paper").label("papers"),
                _active_count(canvas_node, canvas_node.c.kind == "note").label("notes"),
                _active_count(canvas_edge).label("edges"),
            )
            .where(canvas.c.topic_id == topic_id, self._canvas_rows)
            .order_by(canvas.c.updated_at.desc(), canvas.c.id.desc())
        )
        return tuple(CanvasSummary(**_canvas_values(row)) for row in rows)

    def get(self, canvas_id: str) -> Canvas | None:
        rows = self._db.fetch(select(canvas).where(canvas.c.id == canvas_id, self._canvas_rows))
        return Canvas(**_canvas_values(rows[0])) if rows else None

    def add(self, item: Canvas) -> None:
        self._db.write(canvas.insert().values(**asdict(item)))

    def update(self, item: Canvas) -> None:
        self._db.write(canvas.update().where(canvas.c.id == item.id).values(**asdict(item)))

    def touch(self, canvas_id: str, now: str) -> None:
        self._db.write(canvas.update().where(canvas.c.id == canvas_id).values(updated_at=now))

    def delete(self, canvas_id: str, now: str) -> None:
        self._db.write(
            canvas.update().where(canvas.c.id == canvas_id).values(deleted_at=now, updated_at=now)
        )

    def nodes(self, canvas_id: str) -> tuple[CanvasNode, ...]:
        rows = self._db.fetch(
            select(canvas_node)
            .where(canvas_node.c.canvas_id == canvas_id, canvas_node.c.deleted_at.is_(None))
            .order_by(canvas_node.c.created_at, canvas_node.c.id)
        )
        return tuple(CanvasNode(**_active_values(_node_values(row))) for row in rows)

    def edges(self, canvas_id: str) -> tuple[CanvasEdge, ...]:
        rows = self._db.fetch(
            select(canvas_edge)
            .where(canvas_edge.c.canvas_id == canvas_id, canvas_edge.c.deleted_at.is_(None))
            .order_by(canvas_edge.c.created_at, canvas_edge.c.id)
        )
        return tuple(CanvasEdge(**_active_values(dict(row._mapping))) for row in rows)

    def citation_pairs(self, canvas_id: str) -> tuple[tuple[str, str], ...]:
        papers = select(canvas_node.c.paper_id).where(
            canvas_node.c.canvas_id == canvas_id,
            canvas_node.c.deleted_at.is_(None),
            canvas_node.c.paper_id.is_not(None),
        )
        source, target = citation.c.citing_paper_id, citation.c.cited_paper_id
        statement = (
            select(source, target)
            .where(source.in_(papers), target.in_(papers), source != target)
            .distinct()
            .order_by(source, target)
        )
        return tuple((row.citing_paper_id, row.cited_paper_id) for row in self._db.fetch(statement))

    def get_node(self, node_id: str) -> StoredNode | None:
        rows = self._db.fetch(select(canvas_node).where(canvas_node.c.id == node_id))
        return StoredNode(**_node_values(rows[0])) if rows else None

    def get_edge(self, edge_id: str) -> StoredEdge | None:
        rows = self._db.fetch(select(canvas_edge).where(canvas_edge.c.id == edge_id))
        return StoredEdge(**rows[0]._mapping) if rows else None

    def save_node(self, item: CanvasNode, *, new: bool = False) -> None:
        values = _active_values(asdict(item))
        statement = (
            canvas_node.insert() if new else canvas_node.update().where(canvas_node.c.id == item.id)
        )
        self._db.write(statement.values(**values))

    def save_edge(self, item: CanvasEdge, *, new: bool = False) -> None:
        values = _active_values(asdict(item))
        statement = (
            canvas_edge.insert() if new else canvas_edge.update().where(canvas_edge.c.id == item.id)
        )
        self._db.write(statement.values(**values))

    def delete_node(self, node_id: str, now: str, token: str) -> None:
        self._db.write(
            canvas_node.update()
            .where(canvas_node.c.id == node_id)
            .values(deleted_at=now, updated_at=now, deleted_with=token)
        )

    def delete_edge(self, edge_id: str, now: str) -> None:
        self._db.write(
            canvas_edge.update()
            .where(canvas_edge.c.id == edge_id)
            .values(deleted_at=now, updated_at=now)
        )

    def restore_node(self, node_id: str, now: str) -> None:
        self._db.write(
            canvas_node.update()
            .where(canvas_node.c.id == node_id)
            .values(deleted_at=None, deleted_with=None, updated_at=now)
        )

    def delete_incident_edges(self, canvas_id: str, node_id: str, now: str, token: str) -> None:
        self._db.write(
            canvas_edge.update()
            .where(
                canvas_edge.c.canvas_id == canvas_id,
                canvas_edge.c.deleted_at.is_(None),
                or_(canvas_edge.c.source_id == node_id, canvas_edge.c.target_id == node_id),
            )
            .values(deleted_at=now, deleted_with=token, updated_at=now)
        )

    def cascaded_edges(self, canvas_id: str, token: str) -> tuple[CanvasEdge, ...]:
        rows = self._db.fetch(
            select(canvas_edge)
            .where(canvas_edge.c.canvas_id == canvas_id, canvas_edge.c.deleted_with == token)
            .order_by(canvas_edge.c.created_at, canvas_edge.c.id)
        )
        return tuple(CanvasEdge(**_active_values(dict(row._mapping))) for row in rows)

    def deleted_incident_edges(self, canvas_id: str, node_id: str) -> tuple[CanvasEdge, ...]:
        rows = self._db.fetch(
            select(canvas_edge)
            .where(
                canvas_edge.c.canvas_id == canvas_id,
                canvas_edge.c.deleted_at.is_not(None),
                canvas_edge.c.deleted_with.is_not(None),
                or_(canvas_edge.c.source_id == node_id, canvas_edge.c.target_id == node_id),
            )
            .order_by(canvas_edge.c.created_at, canvas_edge.c.id)
        )
        return tuple(CanvasEdge(**_active_values(dict(row._mapping))) for row in rows)

    def restore_edges(self, edge_ids: tuple[str, ...], now: str) -> None:
        if edge_ids:
            self._db.write(
                canvas_edge.update()
                .where(canvas_edge.c.id.in_(edge_ids))
                .values(deleted_at=None, deleted_with=None, updated_at=now)
            )

    def add_revision(self, item: CanvasNoteRevision) -> None:
        self._db.write(canvas_note_revision.insert().values(**asdict(item)))
