import json
from dataclasses import asdict
from hashlib import sha256

import pytest

from litgleaner.application.export_canvas import files, markdown
from litgleaner.domain.canvas import Canvas, CanvasEdge, CanvasNode, CanvasNoteRevision
from litgleaner.domain.export import export_name
from litgleaner.ports.export import ExportCanvas


@pytest.fixture
def canvas_export():
    identifier = "../../台面<script>"
    nodes = (
        CanvasNode("paper", identifier, "paper", 1, 2, "t0", "t1", paper_id="paper-id"),
        CanvasNode(
            "quote",
            identifier,
            "excerpt",
            3,
            4,
            "t0",
            "t1",
            paper_id="paper-id",
            quote="```\n<script>Author's words</script>\n````",
            page=0,
            bbox=(10, 20, 30, 40),
            excerpt_source="fulltext",
        ),
        CanvasNode(
            "note",
            identifier,
            "note",
            5,
            6,
            "t0",
            "t2",
            text="我的判断",
            tag="conclusion",
            resolved=True,
            change_mind="相反证据",
            decided_at="2026-11-27",
        ),
        CanvasNode("frame", identifier, "frame", 7, 8, "t0", "t1", w=100, h=200, name="区域"),
    )
    edges = (
        CanvasEdge("e1", identifier, "quote", "note", "support", "t0", "t1", "我的理由"),
        CanvasEdge("e2", identifier, "note", "quote", "rebut", "t0", "t1", "回应", True),
        CanvasEdge("e3", identifier, "paper", "note", "contrast", "t0", "t1"),
    )
    return ExportCanvas(
        Canvas(identifier, "topic", "[问题](unsafe)<script>", ("goal",), "t0", "t2"),
        nodes,
        edges,
        (CanvasNoteRevision("r1", "note", "过去的想法", "idea", "t0"),),
    )


def test_canvas_files_preserve_every_structured_field_and_use_stable_hashes(canvas_export):
    first = files(canvas_export)
    assert first == files(canvas_export)
    digest = sha256(canvas_export.canvas.id.encode()).hexdigest()
    assert tuple(entry.name for entry in first) == (
        f"canvases/{digest}.md",
        f"canvases/{digest}.json",
    )
    assert json.loads(first[1].content) == json.loads(
        json.dumps(
            {
                "canvas": asdict(canvas_export.canvas),
                "nodes": [asdict(node) for node in canvas_export.nodes],
                "edges": [asdict(edge) for edge in canvas_export.edges],
                "note_revisions": [asdict(revision) for revision in canvas_export.revisions],
            }
        )
    )


def test_canvas_markdown_has_linked_outline_and_separates_authorship(canvas_export):
    text = markdown(canvas_export)
    assert "## 连线大纲" in text
    assert "支持 (support)" in text and "反驳 (rebut)" in text
    assert "对比 (contrast)" in text and "↔" in text
    assert "→" in text and "已回应：是" in text
    assert "[作者原文]" in text and "PDF 第 1 页" in text
    assert f"../{export_name('papers', 'paper-id')}" in text
    assert "[你写的]" in text and "我的判断" in text and "我的理由" in text
    assert "相反证据" in text and "过去的想法" in text
    assert "结论 (conclusion)" in text and "想法 (idea)" in text
    assert "2026-11-27" in text
    assert "\\[问题\\]\\(unsafe\\)&lt;script&gt;" in text
    assert "`````text\n```\n<script>Author's words</script>\n````\n`````" in text
    for node in canvas_export.nodes:
        assert f'id="node-{sha256(node.id.encode()).hexdigest()}"' in text
    assert text.count("我的理由") == 1


def test_empty_canvas_and_missing_page_have_no_invented_content(canvas_export):
    empty = ExportCanvas(canvas_export.canvas, (), (), ())
    assert "## 连线大纲" in markdown(empty)
    excerpt = CanvasNode(
        "abstract",
        empty.canvas.id,
        "excerpt",
        0,
        0,
        "t0",
        "t0",
        paper_id="paper-id",
        quote="Abstract words",
        excerpt_source="abstract",
    )
    text = markdown(ExportCanvas(empty.canvas, (excerpt,), (), ()))
    assert "摘要原文" in text and "页码未记录" in text
    assert "PDF 第" not in text
