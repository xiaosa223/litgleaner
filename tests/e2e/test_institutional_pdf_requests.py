from dataclasses import dataclass, replace

from litgleaner.application import inbox, institutional_pdf
from litgleaner.application.institutional_pdf import InstitutionalPdf, InstitutionalPdfStage
from litgleaner.application.pipeline import run_stage
from litgleaner.domain.errors import WaitingForWork
from litgleaner.ports.fulltext import FullText, FullTextRequest
from tests.e2e.conftest import paper

PDF = b'%PDF-1.7\n{"title": "Institutional Paper"}'


@dataclass
class Scripted:
    outcomes: list[object]
    name: str = "instsci"

    def fetch(self, request: FullTextRequest) -> FullText | None:
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome if isinstance(outcome, FullText) else None


def _target(harness, outcomes):
    harness.write_papers([paper("Institutional Paper", 5)])
    item = inbox.add_identifier(harness.ctx, "10.1000/institutional-paper")
    harness.ctx = replace(harness.ctx, institutional_fulltext=Scripted(outcomes))
    return item.paper_id


def _run(harness):
    run_stage(harness.ctx, InstitutionalPdfStage())


def test_failed_request_explains_why_and_can_be_retried(harness):
    paper_id = _target(
        harness,
        [WaitingForWork("请在 InstSci 浏览器完成学校登录"), FullText(PDF, "subscribed", "instsci")],
    )
    assert institutional_pdf.queue(harness.ctx, paper_id) == InstitutionalPdf("pending")
    _run(harness)
    failed = institutional_pdf.status(harness.ctx, paper_id)
    assert failed.status == "failed"
    assert failed.detail and "请在 InstSci 浏览器完成学校登录" in failed.detail
    assert institutional_pdf.queue(harness.ctx, paper_id) == InstitutionalPdf("pending")
    _run(harness)
    assert institutional_pdf.status(harness.ctx, paper_id) == InstitutionalPdf("ready")


def test_finished_request_without_pdf_can_be_requested_again(harness):
    paper_id = _target(harness, [FullText(PDF, "subscribed", "instsci")])
    institutional_pdf.queue(harness.ctx, paper_id)
    key = f"institutional_pdf:{paper_id}"
    harness.ctx.store.jobs.mark_done(key, harness.ctx.now_iso())
    assert institutional_pdf.status(harness.ctx, paper_id) == InstitutionalPdf("idle")
    assert institutional_pdf.queue(harness.ctx, paper_id) == InstitutionalPdf("pending")
    _run(harness)
    assert institutional_pdf.status(harness.ctx, paper_id) == InstitutionalPdf("ready")


def test_requested_pdf_continues_through_parse_and_extract(harness):
    paper_id = _target(harness, [FullText(PDF, "subscribed", "instsci")])
    institutional_pdf.queue(harness.ctx, paper_id)
    _run(harness)
    harness.run()
    state = harness.ctx.store.papers.get_fulltext(paper_id)
    assert state and state.status == "parsed"
    assert state.provider == "instsci" and state.license_basis == "subscribed"
