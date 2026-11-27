import json
from dataclasses import replace
from hashlib import sha256

from sqlalchemy import event
from typer.testing import CliRunner

from litgleaner.application.export import mine
from litgleaner.application.stages.discover import resolve_record
from litgleaner.cli import app as cli_app
from litgleaner.domain.canvas import Canvas, CanvasEdge, CanvasNode, CanvasNoteRevision
from litgleaner.domain.export import export_name
from litgleaner.domain.paper import SourceRecord
from tests.e2e.test_export_api_cli import BASE, check_manifest, export_ui, unpack

__all__ = ["export_ui"]


def _seed_nodes(repo, paper_id):
    repo.save_node(
        CanvasNode(
            "quote",
            "../../canvas",
            "excerpt",
            1,
            2,
            "t0",
            "t1",
            paper_id=paper_id,
            quote="Author evidence",
            excerpt_source="fulltext",
            page=0,
            bbox=(1, 2, 3, 4),
        ),
        new=True,
    )
    repo.save_node(
        CanvasNode(
            "note",
            "../../canvas",
            "note",
            3,
            4,
            "t0",
            "t1",
            text="用户判断",
            tag="conclusion",
            change_mind="反例",
            decided_at="t1",
        ),
        new=True,
    )


def _seed(harness):
    ctx = harness.ctx
    paper_id = resolve_record(ctx.store.papers, SourceRecord(title="Offline paper"), ctx.now_iso())
    repo = ctx.store.canvases
    repo.add(Canvas("../../canvas", "topic", "我的问题", ("goal",), "t0", "t1"))
    repo.add(Canvas("deleted", "topic", "不导出", (), "t0", "t1"))
    _seed_nodes(repo, paper_id)
    repo.save_edge(
        CanvasEdge(
            "edge",
            "../../canvas",
            "quote",
            "note",
            "support",
            "t0",
            "t1",
            "用户理由",
        ),
        new=True,
    )
    repo.add_revision(CanvasNoteRevision("revision", "note", "旧判断", "idea", "t0"))
    repo.delete("deleted", "t2")


def _assert_canvas_contents(entries):
    contents = {entry.name: entry.content for entry in entries}
    md_path = export_name("canvases", "../../canvas")
    json_path = export_name("canvases", "../../canvas", "json")
    assert f"]({md_path})" in contents["README.md"].decode()
    assert f"]({json_path})" in contents["README.md"].decode()
    structured = json.loads(contents[json_path])
    assert structured["canvas"]["goal_ids"] == ["goal"]
    assert structured["nodes"][1]["bbox"] == [1, 2, 3, 4]
    assert structured["nodes"][1]["page"] == 0
    assert structured["note_revisions"][0]["text"] == "旧判断"
    assert "[作者原文]" in contents[md_path].decode()
    assert "[你写的]" in contents[md_path].decode()
    assert entries[-1].name == "manifest.json"
    manifest = json.loads(entries[-1].content)
    assert manifest["canvases"] == 1
    for record in manifest["files"]:
        assert record["bytes"] == len(contents[record["name"]])
        assert record["sha256"] == sha256(contents[record["name"]]).hexdigest()
    assert {record["name"] for record in manifest["files"]} == set(contents) - {"manifest.json"}
    return contents


def test_personal_export_includes_canvas_formats_links_manifest_and_no_side_effects(
    harness,
    monkeypatch,
):
    _seed(harness)
    ctx = harness.ctx
    repo = ctx.store.canvases
    before = ctx.store.stats()

    def forbidden(*_args, **_kwargs):
        raise AssertionError("Canvas export must only use its existing read snapshot")

    monkeypatch.setattr(ctx.blobs, "get", forbidden)
    monkeypatch.setattr(repo, "get", forbidden)
    monkeypatch.setattr(repo, "nodes", forbidden)
    monkeypatch.setattr(ctx.store._db, "write", forbidden)
    for source in ctx.sources.values():
        monkeypatch.setattr(source, "fetch", forbidden)
    statements = []

    def capture(conn, _cursor, sql, params, _context, _many):
        statements.append((id(conn), sql, params))

    offline = replace(ctx, llm=replace(ctx.llm, routes={}, daily_budget_usd=0))
    engine = ctx.store._db._engine
    event.listen(engine, "before_cursor_execute", capture)
    try:
        entries = list(mine(offline))
    finally:
        event.remove(engine, "before_cursor_execute", capture)
    contents = _assert_canvas_contents(entries)
    selects = [(conn, sql, params) for conn, sql, params in statements if sql.startswith("SELECT")]
    assert len(selects) == 21 and len({conn for conn, _sql, _params in selects}) == 1
    assert all(not params and "ORDER BY" in sql for _conn, sql, params in selects)
    assert all(sql.startswith(("SELECT", "BEGIN")) for _conn, sql, _params in statements)
    assert contents == {entry.name: entry.content for entry in mine(offline)}
    assert ctx.store.stats() == before and harness.llm_calls() == 0


def test_canvas_cli_directory_and_api_zip_match(export_ui):
    harness, client, csrf, _paper_id = export_ui
    _seed(harness)
    response = client.post(BASE, json={}, headers=csrf)
    assert response.status_code == 200, response.text
    downloaded = unpack(response.content)
    output = harness.root / "canvas-export"
    result = CliRunner().invoke(cli_app, ["export", "mine", "--out", str(output)])
    assert result.exit_code == 0, (result.output, result.exception)
    written = {
        path.relative_to(output).as_posix(): path.read_bytes()
        for path in output.rglob("*")
        if path.is_file()
    }
    assert written == downloaded
    assert check_manifest(written)["canvases"] == 1
    assert export_name("canvases", "../../canvas") in written
    assert export_name("canvases", "../../canvas", "json") in written
    assert harness.llm_calls() == 0
