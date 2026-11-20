"""用户逐篇请求机构 PDF：真实服务、锁与存储，外部浏览器用 CLI 回执替代。"""

import json
import subprocess
import time
from dataclasses import replace
from pathlib import Path
from threading import Event

import httpx
from fastapi.testclient import TestClient

from litgleaner.adapters.fulltext.instsci import InstSciFullText
from litgleaner.application import inbox
from litgleaner.application.pipeline import run_on_demand
from litgleaner.infra.config import load_config
from litgleaner.infra.run_lock import try_run_lock
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from litgleaner.service import Service
from tests.e2e.conftest import paper

PENDING = {"status": "pending", "detail": None}


def _download_while_schedule_locked(running, config, endpoint, started, finish):
    with try_run_lock(config) as acquired:
        assert acquired
        running.start()
        try:
            with httpx.Client(base_url=running.base_url, trust_env=False) as live:
                live.get(running.launch_url)
                assert live.post(endpoint).status_code == 403
                headers = {"X-CSRF-Token": live.get("/api/session").json()["csrf_token"]}
                assert live.post(endpoint, headers=headers).json() == PENDING
                assert started.wait(5), "机构下载被调研运行锁阻塞"
                assert live.post(endpoint, headers=headers).json() == PENDING
                finish.set()
                for _ in range(100):
                    if live.get(endpoint).json() == {"status": "ready", "detail": None}:
                        break
                    time.sleep(0.05)
                else:
                    raise AssertionError("机构 PDF 未在原论文中就绪")
        finally:
            finish.set()
            running.stop()


def test_user_requests_institution_pdf_for_one_existing_paper(harness, monkeypatch):
    harness.write_papers([paper("Institutional Paper", 5), paper("Other Paper", 5)])
    target = inbox.add_identifier(harness.ctx, "10.1000/institutional-paper")
    other = inbox.add_identifier(harness.ctx, "10.1000/other-paper")
    requests = []
    started, finish = Event(), Event()
    provider = InstSciFullText(
        {"institution": "Example University", "runs_dir": str(harness.root / "instsci-runs")}
    )

    def browser(args, **kwargs):
        requests.append(Path(args[2]).read_text().strip())
        assert "--no-retry" in args
        assert kwargs["env"]["HOME"].startswith(str(harness.root))
        assert "MINERU_API_TOKEN" not in kwargs["env"]
        started.set()
        assert finish.wait(5)
        out = Path(args[args.index("--output") + 1]) / "complete"
        path = out / "pdfs" / "paper.pdf"
        path.parent.mkdir(parents=True)
        path.write_bytes(b'%PDF-1.7\n{"title": "Institutional Paper"}')
        (out / "manifest.json").write_text(
            json.dumps(
                [
                    {
                        "doi": requests[-1],
                        "status": "success",
                        "verified_match": True,
                        "pdf_path": str(path),
                    }
                ]
            )
        )
        return subprocess.CompletedProcess(args, 0)

    monkeypatch.setenv("MINERU_API_TOKEN", "not-for-the-browser")
    monkeypatch.setattr(
        "litgleaner.adapters.fulltext.instsci.shutil.which", lambda _: "/bin/instsci"
    )
    monkeypatch.setattr("litgleaner.adapters.fulltext.instsci.subprocess.run", browser)
    client = TestClient(
        create_app(
            harness.ctx,
            LocalSecurity(48139, launch_token="test"),
            None,
            context_provider=lambda: harness.ctx,
        ),
        base_url="http://127.0.0.1:48139",
    )
    client.get("/launch?token=test")
    endpoint = f"/api/papers/{target.paper_id}/institutional-pdf"
    assert client.get(endpoint).json() == {"status": "unavailable", "detail": None}
    harness.ctx = replace(harness.ctx, fulltext=(), institutional_fulltext=provider)
    run_on_demand(harness.ctx)
    assert requests == []
    monkeypatch.setattr("litgleaner.service.ON_DEMAND_TICK_SECONDS", 0.05)
    config = load_config(harness.root / "config")
    running = Service(config, harness.ctx, static_dir=None)
    _download_while_schedule_locked(running, config, endpoint, started, finish)
    assert client.get(f"/api/papers/{target.paper_id}/pdf").content.startswith(b"%PDF-")
    assert requests == ["10.1000/institutional-paper"]
    assert client.get(f"/api/papers/{other.paper_id}").json()["has_pdf"] is False
    state = harness.ctx.store.papers.get_fulltext(target.paper_id)
    assert state.provider == "instsci" and state.license_basis == "subscribed"
