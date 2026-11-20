"""Measure a real ask route on one synthetic passage in a disposable reader service."""

import argparse
import hashlib
import json
import re
import shutil
import statistics
import tempfile
import time
from pathlib import Path
from uuid import uuid4

import httpx
import yaml

from litgleaner.adapters.llm.local_agent import close_local_agents
from litgleaner.application.documents import save_document
from litgleaner.application.stages.discover import resolve_record
from litgleaner.bootstrap import build_context
from litgleaner.domain.document import Block, NormalizedDocument
from litgleaner.domain.paper import SourceRecord
from litgleaner.infra.config import load_config
from litgleaner.infra.db.migrate import upgrade_database
from litgleaner.ports.store import FullTextState
from litgleaner.service import Service

ROOT = Path(__file__).resolve().parents[1]
PASSAGE = "The calibrated clock lost three seconds during a 24-hour trial."
QUESTION = "用一句中文回答，校准后的时钟在试验中慢了多少？请引用原文。"


def isolate(root: Path, config: Path, route: str, effort: str) -> Path:
    directory = root / "config"
    shutil.copytree(ROOT / "tests/fixtures/demo_config", directory)
    shutil.rmtree(directory / "topics")
    (directory / "topics").mkdir()
    shutil.copytree(ROOT / "prompts", root / "prompts")
    (directory / "sources.yaml").write_text("sources: {}\n")
    (directory / "channels.yaml").write_text("channels: {}\nroutes: []\n")
    settings = yaml.safe_load((config / "llm.yaml").read_text())
    ask = settings["tasks"]["ask"]
    settings["tasks"] = {"ask": ask}
    settings["providers"] = {ask["provider"]: settings["providers"][ask["provider"]]}
    prefs = settings.setdefault("local_agents", {})
    prefs["selected"] = None if route == "api" else route
    if effort == "default":
        prefs.pop("reasoning_effort", None)
    elif effort != "configured":
        if route != "api":
            prefs["reasoning_effort"] = effort
        else:
            provider = settings["providers"][ask["provider"]]
            if provider["adapter"] != "openai_chat":
                raise ValueError("An effort override is only supported here for OpenAI Chat")
            extra_body = provider.setdefault("options", {}).setdefault("extra_body", {})
            extra_body["reasoning_effort"] = effort
    (directory / "llm.yaml").write_text(yaml.safe_dump(settings))
    return directory


def seed(ctx):
    paper = resolve_record(ctx.store.papers, SourceRecord(title="Calibration trial"), ctx.now_iso())
    doc = NormalizedDocument(
        1,
        hashlib.sha256(PASSAGE.encode()).hexdigest(),
        "benchmark",
        "Calibration trial",
        (Block("text", PASSAGE, 0),),
        (),
        "ok",
    )
    key, _ = save_document(ctx, doc)
    ctx.store.papers.save_fulltext(FullTextState(paper, "parsed", doc_key=key), ctx.now_iso())
    ctx.store.reader.set_state(paper, "reading", None, ctx.now_iso())
    return paper


def ask(client, paper, csrf):
    def post(path, body):
        response = client.post(path, headers=csrf, json=body)
        response.raise_for_status()
        return response.json()

    thread = post("/api/qa/threads", {"scope": "paper", "paper_id": paper})
    start = time.perf_counter()

    def elapsed():
        return round(1000 * (time.perf_counter() - start))

    created = post(
        f"/api/qa/threads/{thread['id']}/messages",
        {
            "text": QUESTION,
            "selection": PASSAGE,
            "page": 0,
            "request_id": uuid4().hex,
        },
    )
    stamps = {"accepted": elapsed()}
    path = f"/api/qa/questions/{created['question']['id']}"
    event = ""
    with client.stream("GET", f"{path}/events") as stream:
        stream.raise_for_status()
        for line in stream.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            if not line.startswith("data: "):
                continue
            data = json.loads(line[6:])
            if event == "phase":
                stamps.setdefault(data["phase"], elapsed())
            elif event == "draft" and data["text"].strip():
                stamps.setdefault("first_text", elapsed())
                if re.search(r"[。！？]|[.!?](?:\s|$)", data["text"]):
                    stamps.setdefault("first_sentence", elapsed())
            elif event in {"error", "final", "not_live"}:
                stamps[event] = elapsed()
    view = client.get(path).json()
    answer = view.get("answer")
    cited = bool(
        answer
        and any(
            c["quote"] and c["quote"] in PASSAGE
            for s in answer["statements"]
            for c in s["citations"]
        )
    )
    return {
        "ms": stamps,
        "state": view["state"],
        "code": view.get("code"),
        "verified_citation": cited,
        "model": answer.get("model") if answer else None,
    }


def measure(client, paper, csrf, args):
    def sample():
        if args.mode == "cold":
            close_local_agents()
        return ask(client, paper, csrf)

    if args.mode == "warm":
        sample()
    results = []
    for i in range(args.repetitions):
        result = sample()
        record = {"route": args.route, "effort": args.effort, "mode": args.mode, "sample": i + 1}
        print(json.dumps({**record, **result}), flush=True)
        if result["state"] != "done" or not result["verified_citation"]:
            raise SystemExit("Question did not complete with a verified citation.")
        results.append(result["ms"])
    keys = ("accepted", "first_text", "first_sentence", "final")
    medians = {k: statistics.median(r[k] for r in results if k in r) for k in keys}
    print(json.dumps({"median_ms": medians, "route": args.route, "mode": args.mode}), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config")
    parser.add_argument("--route", choices=["codex", "claude", "qoder", "api"], required=True)
    parser.add_argument(
        "--effort",
        choices=["configured", "default", "low", "medium", "high"],
        default="configured",
        help="default drops the configured effort so the adapter default applies",
    )
    parser.add_argument("--mode", choices=["cold", "warm"], default="warm")
    parser.add_argument("--repetitions", type=int, choices=range(1, 11), default=3)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="litgleaner-qa-") as tmp:
        config = load_config(isolate(Path(tmp), args.config, args.route, args.effort))
        config.database_path.parent.mkdir(parents=True, exist_ok=True)
        upgrade_database(config.database_url)
        ctx = build_context(config, allow_missing_llm_keys=True)
        if "ask" not in ctx.llm.routes:
            raise SystemExit("The configured API ask route has no available credentials.")
        paper = seed(ctx)
        service = Service(config, ctx, static_dir=None)
        service.start()
        try:
            with httpx.Client(base_url=service.base_url, timeout=240, trust_env=False) as client:
                client.get(service.launch_url)
                csrf = {"X-CSRF-Token": client.get("/api/session").json()["csrf_token"]}
                measure(client, paper, csrf, args)
        finally:
            service.stop()


if __name__ == "__main__":
    main()
