import io

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from litgleaner.application import inbox
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.e2e.conftest import paper


def _pdf(doi):
    document = PdfWriter()
    document.add_blank_page(width=100, height=100)
    document.add_metadata({"/DOI": doi})
    output = io.BytesIO()
    document.write(output)
    return output.getvalue()


def test_browser_pdf_only_attaches_to_the_requested_doi(harness):
    harness.write_papers([paper("Institutional Paper", 5), paper("Other Paper", 5)])
    target = inbox.add_identifier(harness.ctx, "10.1000/institutional-paper")
    other = inbox.add_identifier(harness.ctx, "10.1000/other-paper")
    origin = "http://127.0.0.1:48139"
    client = TestClient(
        create_app(harness.ctx, LocalSecurity(48139, "test"), None), base_url=origin
    )
    client.get("/launch?token=test")
    headers = {
        "X-CSRF-Token": client.get("/api/session").json()["csrf_token"],
        "Origin": origin,
        "Content-Type": "application/pdf",
    }
    url = "/api/inbox/files"
    pdf = _pdf("10.1000/institutional-paper")
    params = {"paper_id": target.paper_id, "browser_doi": "10.1000/institutional-paper"}
    assert client.post(url, params=params, content=pdf).status_code == 403
    assert client.post(url, params=params, content=b"<html>", headers=headers).status_code == 422
    assert (
        client.post(
            url, params={**params, "paper_id": other.paper_id}, content=pdf, headers=headers
        ).status_code
        == 422
    )
    assert (
        client.post(
            url, params=params, content=_pdf("10.1000/other-paper"), headers=headers
        ).status_code
        == 422
    )
    assert client.post(url, params=params, content=_pdf(""), headers=headers).status_code == 422
    result = client.post(url, params=params, content=pdf, headers=headers)
    assert result.json()["paper_id"] == target.paper_id
    state = harness.ctx.store.papers.get_fulltext(target.paper_id)
    assert state and (state.provider, state.license_basis) == ("browser", "subscribed")
    assert client.get(f"/api/papers/{target.paper_id}/pdf").content == pdf
    assert client.get(f"/api/papers/{other.paper_id}").json()["has_pdf"] is False
