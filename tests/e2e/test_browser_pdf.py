import io

from fastapi.testclient import TestClient
from pypdf import PdfWriter

from litgleaner.application import inbox
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.e2e.conftest import paper
from tests.helpers.pdf import make_pdf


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


def _client(harness):
    origin = "http://127.0.0.1:48139"
    client = TestClient(
        create_app(harness.ctx, LocalSecurity(48139, "test", instance_id="instance-a"), None),
        base_url=origin,
    )
    client.get("/launch?token=test")
    headers = {
        "X-CSRF-Token": client.get("/api/session").json()["csrf_token"],
        "Origin": origin,
        "Content-Type": "application/pdf",
    }
    return client, headers


def test_browser_pdf_without_identifier_needs_the_title_on_the_first_page(harness):
    harness.write_papers([paper("Graph Signal Denoising With Priors", 5)])
    target = inbox.add_identifier(harness.ctx, "10.1000/graph-signal-denoising-with-priors")
    client, headers = _client(harness)
    params = {
        "paper_id": target.paper_id,
        "browser_doi": "10.1000/graph-signal-denoising-with-priors",
    }
    url = "/api/inbox/files"
    unrelated = make_pdf([["A Different Study Of Rivers", "Body text"]])
    assert client.post(url, params=params, content=unrelated, headers=headers).status_code == 422
    matching = make_pdf([["GRAPH SIGNAL", "denoising with priors", "Body text"]])
    result = client.post(url, params=params, content=matching, headers=headers)
    assert result.status_code == 200
    assert result.json()["paper_id"] == target.paper_id


def test_browser_pdf_rejects_a_different_identifier_even_when_the_title_matches(harness):
    harness.write_papers([paper("Graph Signal Denoising With Priors", 5)])
    target = inbox.add_identifier(harness.ctx, "10.1000/graph-signal-denoising-with-priors")
    client, headers = _client(harness)
    params = {
        "paper_id": target.paper_id,
        "browser_doi": "10.1000/graph-signal-denoising-with-priors",
    }
    content = make_pdf([["Graph Signal Denoising With Priors", "arXiv:2401.01234"]])
    response = client.post("/api/inbox/files", params=params, content=content, headers=headers)
    assert response.status_code == 422


def test_instance_identity_is_served_only_to_a_local_session(harness):
    client, _ = _client(harness)
    assert client.get("/api/instance").json() == {"instance_id": "instance-a"}
    anonymous = TestClient(
        create_app(harness.ctx, LocalSecurity(48139, "test", instance_id="instance-a"), None),
        base_url="http://127.0.0.1:48139",
    )
    assert anonymous.get("/api/instance").status_code == 401
    forged = anonymous.get("/api/instance", headers={"Host": "evil.example"})
    assert forged.status_code == 400
