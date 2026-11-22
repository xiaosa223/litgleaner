"""Build the research-canvas demo from a read-only LitGleaner database.

Usage:
  python3 -I docs/experiments/2026-11-22-desk-demo/build.py \
    --db data/litgleaner.db --blobs data/blobs --out data/desk-demo
"""

import argparse
import json
import re
import shutil
import sqlite3
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Any

Json = dict[str, Any]

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
ICON_DIR = REPO / "web/node_modules/lucide-react/dist/esm/icons"
TOKENS = REPO / "web/src/tokens.css"
STATIC = ("index.html", "desk.css", "desk.js")
LIST_FIELDS = ("datasets", "results", "limitations", "claims", "metrics", "highlights")
EDGE_TYPES = ("support", "rebut", "cause", "premise", "contrast", "example", "related")
NOTE_TAGS = ("idea", "question", "gap", "conclusion")


class BuildError(Exception):
    pass


def norm(text: str | None) -> str:
    return " ".join(unicodedata.normalize("NFKC", text or "").split())


def connect(db: str) -> sqlite3.Connection:
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    return con


def one(con: sqlite3.Connection, sql: str, *args: object) -> Json | None:
    row = con.execute(sql, args).fetchone()
    return dict(row) if row else None


def load_paper(con: sqlite3.Connection, pid: str) -> Json:
    paper = one(
        con,
        "select id, title, abstract, authors, venue, published_at from paper where id=?",
        pid,
    )
    if paper is None:
        raise BuildError(f"paper {pid} not in database")
    ext = one(con, "select data from extraction where paper_id=? order by id desc limit 1", pid)
    state = one(con, "select status from reading_state where paper_id=?", pid)
    full = one(con, "select status, pdf_sha256 from fulltext where paper_id=?", pid)
    pdf = None
    if full and full["pdf_sha256"]:
        art = one(
            con, "select blob_key from artifact where sha256=? and kind='pdf'", full["pdf_sha256"]
        )
        pdf = art and art["blob_key"]
    return {
        "id": pid,
        "title": paper["title"],
        "abstract": paper["abstract"] or "",
        "authors": json.loads(paper["authors"] or "[]"),
        "venue": paper["venue"],
        "year": (paper["published_at"] or "")[:4],
        "status": state and state["status"],
        "fulltext": full and full["status"],
        "extraction": json.loads(ext["data"]) if ext else None,
        "pdf": pdf,
    }


def items(extraction: Json, field: str) -> list[Json]:
    value = extraction.get(field)
    if value is None:
        return []
    return value if field in LIST_FIELDS else [value]


def resolve_quote(paper: Json, ref: Json, where: str) -> Json:
    ext = paper["extraction"]
    if ext is None:
        raise BuildError(f"{where}: {paper['id']} has no extraction")
    pool = items(ext, ref["field"])
    index = ref.get("i", 0)
    if index >= len(pool):
        raise BuildError(f"{where}: {ref['field']}[{index}] missing")
    item = pool[index]
    quote = item.get("quote")
    if not quote or not item.get("verified"):
        raise BuildError(f"{where}: excerpt must be a verified author quote")
    shown = ref.get("sub") or quote
    if norm(shown) not in norm(quote):
        raise BuildError(f"{where}: excerpt is not a substring of the author quote")
    bbox = None
    for hl in ext.get("highlights") or []:
        same_page = hl.get("page") == item.get("page")
        if same_page and hl.get("bbox") and norm(hl["quote"])[:60] in norm(quote):
            bbox = hl["bbox"]
            break
    return {"quote": shown, "page": item.get("page"), "bbox": bbox}


def check_graph(desk: Json, papers: dict[str, Json]) -> None:
    ids = {node["id"] for node in desk["nodes"]}
    if len(ids) != len(desk["nodes"]):
        raise BuildError("duplicate node id")
    for node in desk["nodes"]:
        where = f"node {node['id']}"
        if node["kind"] in ("paper", "excerpt") and node["paper"] not in papers:
            raise BuildError(f"{where}: paper not on desk")
        if node["kind"] == "excerpt":
            node.update(resolve_quote(papers[node["paper"]], node.pop("ref"), where))
        if node["kind"] == "note" and node["tag"] not in NOTE_TAGS:
            raise BuildError(f"{where}: unknown note tag")
    for edge in desk["edges"]:
        if edge["from"] not in ids or edge["to"] not in ids:
            raise BuildError(f"edge {edge['id']}: unknown endpoint")
        if edge["type"] not in EDGE_TYPES:
            raise BuildError(f"edge {edge['id']}: unknown type")


def citations(con: sqlite3.Connection, ids: list[str]) -> list[Json]:
    marks = ",".join("?" * len(ids))
    rows = con.execute(
        f"select citing_paper_id a, cited_paper_id b from citation "
        f"where citing_paper_id in ({marks}) and cited_paper_id in ({marks}) "
        "and citing_paper_id != cited_paper_id group by 1, 2",
        [*ids, *ids],
    ).fetchall()
    return [dict(r) for r in rows]


def page_size(pdf: Path) -> list[float]:
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    match = re.search(r"Page size:\s+([\d.]+) x ([\d.]+)", out)
    return [float(match.group(1)), float(match.group(2))] if match else [595.0, 842.0]


def render_pages(desk: Json, papers: dict[str, Json], blobs: Path, out: Path) -> None:
    wanted: dict[str, set[int]] = {pid: {0} for pid, p in papers.items() if p["pdf"]}
    for node in desk["nodes"]:
        if node["kind"] == "excerpt" and node["paper"] in wanted and node["page"] is not None:
            wanted[node["paper"]].add(node["page"])
    pages_dir = out / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    for pid, pages in wanted.items():
        pdf = blobs / papers[pid]["pdf"]
        papers[pid]["page_size"] = page_size(pdf)
        papers[pid]["pages"] = sorted(pages)
        for page in pages:
            number = str(page + 1)
            target = str(pages_dir / f"{pid}-{page}")
            command = ["pdftoppm", "-r", "110", "-png", "-singlefile", "-f", number, "-l", number]
            subprocess.run([*command, str(pdf), target], check=True, capture_output=True)


def icon_svg(name: str) -> str:
    source = (ICON_DIR / f"{name}.mjs").read_text(encoding="utf-8")
    alias = re.search(r"export \{ default \} from '\./([\w-]+)\.mjs'", source)
    if alias:
        return icon_svg(alias.group(1))
    nodes = re.findall(r'\[\s*"(\w+)",\s*\{([^}]*)\}\s*\]', source)
    if not nodes:
        raise BuildError(f"icon {name} not found")
    parts = []
    for tag, attrs in nodes:
        pairs = [(k, v) for k, v in re.findall(r'(\w+): "([^"]*)"', attrs) if k != "key"]
        parts.append(f"<{tag} " + " ".join(f'{k}="{v}"' for k, v in pairs) + "/>")
    return "".join(parts)


def build(args: argparse.Namespace) -> None:
    desk = json.loads((HERE / "desk.json").read_text(encoding="utf-8"))
    con = connect(args.db)
    papers = {}
    for entry in desk["papers"]:
        papers[entry["id"]] = {**load_paper(con, entry["id"]), "label": entry["label"]}
    shelf = []
    for pid in desk.pop("candidates"):
        paper = load_paper(con, pid)
        if "RflyMAD" not in paper["abstract"] and "RflyMAD" not in paper["title"]:
            raise BuildError(f"candidate {pid} does not mention RflyMAD")
        shelf.append({**paper, "label": paper["title"].split(":")[0][:22], "candidate": True})
    check_graph(desk, papers)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    render_pages(desk, papers, Path(args.blobs), out)
    for paper in [*papers.values(), *shelf]:
        paper.pop("extraction", None)
    desk["papers"] = [*papers.values(), *shelf]
    desk["citations"] = citations(con, list(papers))
    icons = {name: icon_svg(name) for name in desk.pop("icons")}
    payload = json.dumps({"desk": desk, "icons": icons}, ensure_ascii=False)
    (out / "data.js").write_text(f"window.DESK_DATA = {payload};\n", encoding="utf-8")
    for name in STATIC:
        shutil.copy(HERE / name, out / name)
    shutil.copy(TOKENS, out / "tokens.css")
    excerpts = sum(1 for node in desk["nodes"] if node["kind"] == "excerpt")
    print(
        f"built {out}: {len(desk['nodes'])} nodes, {len(desk['edges'])} edges, "
        f"{excerpts} excerpts verified, {len(icons)} icons"
    )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", required=True)
    parser.add_argument("--blobs", required=True)
    parser.add_argument("--out", required=True)
    try:
        build(parser.parse_args())
    except BuildError as err:
        print(f"build failed: {err}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
