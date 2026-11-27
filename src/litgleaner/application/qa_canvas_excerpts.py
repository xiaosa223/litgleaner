"""画布摘句优先使用规范原文；摘要上下文不冒充页级引用。"""

from collections.abc import Mapping
from dataclasses import asdict
from typing import Any

from litgleaner.application.stale_inputs import StaleInputs
from litgleaner.domain.evidence import verify_quote
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.qa_memory import QASource


def fulltext(basis: StaleInputs, canvas_id: str) -> tuple[QASource, ...]:
    result = []
    for node in basis.snapshot.canvas_nodes:
        if (
            node.canvas_id != canvas_id
            or node.kind != "excerpt"
            or node.excerpt_source != "fulltext"
        ):
            continue
        if node.paper_id is None or node.quote is None or node.page is None:
            continue
        try:
            document = basis.document(node.paper_id)
        except ValueError:
            continue
        original = "\n".join(block.text for block in document.blocks if block.page == node.page)
        state = basis.snapshot.fulltexts[node.paper_id]
        if state.doc_key is not None and verify_quote(node.quote, original):
            result.append(
                QASource(
                    "canvas_excerpt:" + node.id,
                    node.paper_id,
                    "author",
                    node.quote,
                    node.page,
                    state.doc_key,
                )
            )
    return tuple(result)


def abstracts(basis: StaleInputs, canvas_id: str) -> list[dict[str, Any]]:
    result = []
    for node in basis.snapshot.canvas_nodes:
        if (
            node.canvas_id != canvas_id
            or node.kind != "excerpt"
            or node.excerpt_source != "abstract"
        ):
            continue
        paper = basis.papers.get(node.paper_id or "")
        if (
            paper is None
            or node.quote is None
            or not verify_quote(node.quote, paper.abstract or "")
        ):
            continue
        result.append(
            {
                "id": node.id,
                "paper_id": paper.id,
                "quote": node.quote,
                "source": "abstract",
                "label": "[作者原文] 摘要，无 PDF 页码，不作为页级引文",
                "version": stable_hash({"node": asdict(node), "abstract": paper.abstract}),
            }
        )
    return result


def check(basis: StaleInputs, manifest: Mapping[str, Any], canvas_id: str) -> bool:
    selected = manifest.get("canvas_excerpts")
    if not isinstance(selected, list):
        return False
    current = {row["id"]: row for row in abstracts(basis, canvas_id)}
    return all(isinstance(row, dict) and current.get(row.get("id")) == row for row in selected)


def state(basis: StaleInputs, manifest: Mapping[str, Any], canvas_id: str) -> dict[str, Any]:
    selected = {row.get("id") for row in manifest.get("canvas_excerpts", ())}
    fulltext_ids = {row.get("id") for row in manifest.get("sources", ())}
    return {
        "abstracts": [row for row in abstracts(basis, canvas_id) if row["id"] in selected],
        "fulltexts": [
            asdict(node)
            for node in basis.snapshot.canvas_nodes
            if "canvas_excerpt:" + node.id in fulltext_ids
        ],
    }
