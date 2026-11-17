"""机构全文清单经真实存储、解析与提取流程，外部浏览器用 CLI 回执替代。"""

import json
import subprocess
from dataclasses import replace
from pathlib import Path

from litgleaner.adapters.fulltext.instsci import InstSciFullText
from litgleaner.application import inbox
from tests.e2e.conftest import paper


def test_institutional_pdf_enters_existing_pipeline(harness, monkeypatch):
    harness.write_papers([paper("Institutional Paper", 5)])
    item = inbox.add_identifier(harness.ctx, "10.1000/institutional-paper")
    assert item.paper_id
    monkeypatch.setattr(
        "litgleaner.adapters.fulltext.instsci.shutil.which", lambda _: "/bin/instsci"
    )

    def run(args, **kwargs):
        out = Path(args[args.index("--output") + 1])
        folder = out / "complete" / "pdfs"
        folder.mkdir(parents=True)
        path = folder / "paper.pdf"
        path.write_bytes(b'%PDF-1.7\n{"title": "Institutional Paper"}')
        (out / "complete" / "manifest.json").write_text(
            json.dumps(
                [
                    {
                        "doi": "10.1000/institutional-paper",
                        "status": "success",
                        "verified_match": True,
                        "pdf_path": str(path),
                    }
                ]
            ),
            encoding="utf-8",
        )
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setattr("litgleaner.adapters.fulltext.instsci.subprocess.run", run)
    provider = InstSciFullText(
        {
            "institution": "Example University",
            "runs_dir": str(harness.root / "instsci-runs"),
        }
    )
    harness.ctx = replace(harness.ctx, fulltext=(provider,))
    harness.run()
    state = harness.ctx.store.papers.get_fulltext(item.paper_id)
    assert state and state.status == "parsed"
    assert state.provider == "instsci" and state.license_basis == "subscribed"
    assert harness.ctx.store.papers.get_extraction(item.paper_id) is not None
