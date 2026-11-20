"""解析器升级后的显式重新解析：只处理同一解析器的旧版本，零模型费用（ADR 0029）。"""

import json
from dataclasses import replace

from typer.testing import CliRunner

from litgleaner.application import reparse
from litgleaner.application.documents import document_key
from litgleaner.application.stages.extract import extraction_is_stale
from litgleaner.cli import app
from tests.e2e.conftest import Harness, paper


def _parsed(harness: Harness, monkeypatch) -> list[str]:
    """先用 fake_parser@1 解析，再把当前解析器升级到 @2。"""
    harness.write_papers([paper("First alpha", 5), paper("Second alpha", 4)])
    assert harness.run().ok
    monkeypatch.setattr(type(harness.ctx.parser), "parser_id", "fake_parser@2")
    return sorted(harness.ctx.store.papers.papers_with_fulltext_status("parsed"))


def _produced_by(harness: Harness, paper_id: str, parser_id: str) -> None:
    store = harness.ctx.store.papers
    state = store.get_fulltext(paper_id)
    assert state is not None and state.pdf_sha256
    key = document_key(state.pdf_sha256, parser_id)
    store.save_fulltext(replace(state, doc_key=key), harness.ctx.now_iso())


def test_only_older_versions_of_the_current_parser_are_listed(harness, monkeypatch):
    older, other = _parsed(harness, monkeypatch)
    _produced_by(harness, other, "mineru_cloud@vlm")
    assert [item.paper_id for item in reparse.outdated(harness.ctx)] == [older]
    assert reparse.outdated(harness.ctx, (other,)) == []


def test_queued_papers_are_parsed_again_without_model_calls(harness, monkeypatch):
    older, _ = _parsed(harness, monkeypatch)
    calls = harness.llm_calls()
    queued = reparse.queue(harness.ctx, reparse.outdated(harness.ctx, (older,)))
    assert [item.paper_id for item in queued] == [older]
    assert harness.ctx.store.papers.get_fulltext(older).status == "available"
    assert harness.run(only="parse").ok
    state = harness.ctx.store.papers.get_fulltext(older)
    assert state.status == "parsed" and state.doc_key.endswith(".fake_parser_2.json.zst")
    assert harness.llm_calls() == calls
    assert extraction_is_stale(harness.ctx, older)
    assert reparse.outdated(harness.ctx, (older,)) == []


def test_queue_skips_papers_that_changed_after_the_preview(harness, monkeypatch):
    older, other = _parsed(harness, monkeypatch)
    preview = reparse.outdated(harness.ctx)
    _produced_by(harness, older, "fake_parser@2")
    assert [item.paper_id for item in reparse.queue(harness.ctx, preview)] == [other]


def test_cli_previews_by_default_and_queues_with_execute(harness, monkeypatch):
    older, _ = _parsed(harness, monkeypatch)
    config = str(harness.root / "config")
    preview = CliRunner().invoke(app, ["reparse", "--config", config])
    assert preview.exit_code == 0, preview.output
    assert older in [item["paper_id"] for item in json.loads(preview.stdout)]
    assert harness.ctx.store.papers.get_fulltext(older).status == "parsed"
    queued = CliRunner().invoke(app, ["reparse", "--config", config, "--execute"])
    assert queued.exit_code == 0, queued.output
    assert harness.ctx.store.papers.get_fulltext(older).status == "available"
