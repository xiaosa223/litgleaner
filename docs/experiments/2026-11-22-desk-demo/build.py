"""Build the research-desk demo from a read-only LitGleaner database.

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


def load_paper(con: sqlite3.Connection, pid: str, topic: str) -> Json:
    paper = one(
        con,
        "select id, title, abstract, authors, venue, published_at, citation_count "
        "from paper where id=?",
        pid,
    )
    if paper is None:
        raise BuildError(f"paper {pid} not in database")
    ext = one(con, "select data from extraction where paper_id=? order by id desc limit 1", pid)
    state = one(con, "select status from reading_state where paper_id=?", pid)
    full = one(con, "select status, pdf_sha256 from fulltext where paper_id=?", pid)
    score = one(
        con,
        "select s.score, s.tier, s.provisional from score s "
        "join assessment a on a.id=s.assessment_id where a.topic_id=? and a.paper_id=? "
        "order by s.provisional asc, s.created_at desc limit 1",
        topic,
        pid,
    )
    pdf = None
    if full and full["pdf_sha256"]:
        art = one(
            con, "select blob_key from artifact where sha256=? and kind='pdf'", full["pdf_sha256"]
        )
        pdf = art and art["blob_key"]
    return {
        "id": pid,
        "title": paper["title"],
        "abstract": paper["abstract"],
        "authors": json.loads(paper["authors"] or "[]"),
        "venue": paper["venue"],
        "year": (paper["published_at"] or "")[:4],
        "cited_by": paper["citation_count"],
        "status": state and state["status"],
        "fulltext": full and full["status"],
        "score": score,
        "extraction": json.loads(ext["data"]) if ext else None,
        "pdf": pdf,
    }


def items(extraction: Json, field: str) -> list[Json]:
    value = extraction.get(field)
    if value is None:
        return []
    return value if field in LIST_FIELDS else [value]


def resolve(paper: Json, ref: Json, where: str) -> Json:
    ext = paper["extraction"]
    if ext is None:
        raise BuildError(f"{where}: {paper['id']} has no extraction")
    pool = items(ext, ref["field"])
    if ref.get("i", 0) >= len(pool):
        raise BuildError(f"{where}: {ref['field']}[{ref.get('i', 0)}] missing")
    item = pool[ref.get("i", 0)]
    quote = item.get("quote")
    if not quote:
        raise BuildError(f"{where}: {ref['field']} has no author quote")
    if not item.get("verified") and not ref.get("allow_unverified"):
        raise BuildError(
            f"{where}: quote not verified; mark allow_unverified to show it as unverified"
        )
    shown = ref.get("sub") or quote
    if norm(shown) not in norm(quote):
        raise BuildError(f"{where}: excerpt is not a substring of the author quote")
    bbox = None
    for hl in ext.get("highlights") or []:
        if (
            hl.get("page") == item.get("page")
            and hl.get("bbox")
            and norm(hl["quote"])[:60] in norm(quote)
        ):
            bbox = hl["bbox"]
            break
    return {
        "quote": shown,
        "page": item.get("page"),
        "verified": bool(item.get("verified")),
        "bbox": bbox,
    }


def resolve_axis_cells(desk: Json, papers: dict[str, Json]) -> None:
    for axis in desk["axes"]:
        for pid, cell in (axis.get("cells") or {}).items():
            if pid not in papers:
                raise BuildError(f"axis {axis['id']}: unknown paper {pid}")
            where = f"axis {axis['id']} / {papers[pid]['label']}"
            cell["evidence"] = [
                resolve(papers[pid], ref, where) for ref in cell.get("evidence", [])
            ]


def resolve_claims(desk: Json, papers: dict[str, Json]) -> None:
    for claim in desk["claims"]:
        for ev in claim["evidence"]:
            if "field" in ev:
                ev.update(resolve(papers[ev["paper"]], ev, f"claim {claim['id']}"))


def citations(con: sqlite3.Connection, ids: list[str]) -> list[Json]:
    marks = ",".join("?" * len(ids))
    rows = con.execute(
        f"select citing_paper_id a, cited_paper_id b, count(*) n from citation "
        f"where citing_paper_id in ({marks}) and cited_paper_id in ({marks}) "
        "and citing_paper_id != cited_paper_id group by 1, 2",
        [*ids, *ids],
    ).fetchall()
    return [dict(r) for r in rows]


def page_size(pdf: Path) -> list[float]:
    out = subprocess.run(["pdfinfo", str(pdf)], capture_output=True, text=True, check=True).stdout
    match = re.search(r"Page size:\s+([\d.]+) x ([\d.]+)", out)
    return [float(match.group(1)), float(match.group(2))] if match else [595.0, 842.0]


def render_pages(papers: dict[str, Json], blobs: Path, out: Path) -> None:
    pages_dir = out / "pages"
    pages_dir.mkdir(parents=True, exist_ok=True)
    wanted = {}
    for paper in papers.values():
        if paper["pdf"]:
            wanted.setdefault(paper["id"], set()).add(0)
    for paper in papers.values():
        for page in paper.pop("_pages", set()):
            if paper["pdf"]:
                wanted[paper["id"]].add(page)
    for pid, pages in wanted.items():
        pdf = blobs / papers[pid]["pdf"]
        papers[pid]["page_size"] = page_size(pdf)
        papers[pid]["pages"] = sorted(pages)
        for page in pages:
            target = pages_dir / f"{pid}-{page}"
            subprocess.run(
                [
                    "pdftoppm",
                    "-r",
                    "110",
                    "-png",
                    "-singlefile",
                    "-f",
                    str(page + 1),
                    "-l",
                    str(page + 1),
                    str(pdf),
                    str(target),
                ],
                check=True,
                capture_output=True,
            )


def collect_pages(desk: Json, papers: dict[str, Json]) -> None:
    def note(pid: str, ev: Json) -> None:
        if ev.get("page") is not None:
            papers[pid].setdefault("_pages", set()).add(ev["page"])

    for axis in desk["axes"]:
        for pid, cell in (axis.get("cells") or {}).items():
            for ev in cell["evidence"]:
                note(pid, ev)
    for paper in papers.values():
        ext = paper["extraction"] or {}
        for field in ("method", "datasets", "results"):
            for item in items(ext, field):
                if item.get("page") is not None:
                    paper.setdefault("_pages", set()).add(item["page"])
    for claim in desk["claims"]:
        for ev in claim["evidence"]:
            if "quote" in ev:
                note(ev["paper"], ev)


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
        paper = load_paper(con, entry["id"], desk["topic"]["id"])
        paper.update(label=entry["label"], pile=entry["pile"])
        papers[entry["id"]] = paper
    for entry in desk["candidates"]:
        paper = load_paper(con, entry["id"], desk["topic"]["id"])
        if "RflyMAD" not in (paper["abstract"] or "") and "RflyMAD" not in paper["title"]:
            raise BuildError(f"candidate {entry['id']} does not mention RflyMAD")
        entry.update(
            title=paper["title"],
            venue=paper["venue"],
            year=paper["year"],
            abstract=(paper["abstract"] or "")[:600],
        )
    resolve_axis_cells(desk, papers)
    resolve_claims(desk, papers)
    collect_pages(desk, papers)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    render_pages(papers, Path(args.blobs), out)
    desk["papers"] = [papers[e["id"]] for e in desk["papers"]]
    desk["citations"] = citations(con, list(papers))
    icons = {name: icon_svg(name) for name in desk.pop("icons")}
    payload = json.dumps({"desk": desk, "icons": icons}, ensure_ascii=False)
    (out / "data.js").write_text(f"window.DESK_DATA = {payload};\n", encoding="utf-8")
    for name in STATIC:
        shutil.copy(HERE / name, out / name)
    shutil.copy(TOKENS, out / "tokens.css")
    quotes = sum(len(c["evidence"]) for a in desk["axes"] for c in (a.get("cells") or {}).values())
    print(f"built {out}: {len(papers)} papers, {quotes} axis quotes verified, {len(icons)} icons")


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
