import pytest
from tests.helpers.http import Router, fixture_json, public_resolver
from tests.helpers.pdf import make_pdf

from litgleaner.adapters.fulltext.openaire import OpenAireFullText
from litgleaner.domain.errors import SchemaChanged
from litgleaner.domain.identity import Alias
from litgleaner.ports.fulltext import FullText, FullTextRequest

PATH = "/graph/v3/research-products"
DOI = "10.1234/signals"
TITLE = "Signal Analysis for Fault Diagnosis"
REQUEST = FullTextRequest("P", TITLE, (Alias("doi", DOI),))
PDF = make_pdf([[TITLE]])


def _provider(router: Router) -> OpenAireFullText:
    return OpenAireFullText(
        {"min_interval_seconds": 0}, transport=router.transport, resolver=public_resolver
    )


def test_fulltext_filters_products_instances_and_prioritizes_pdf():
    router = Router().reply(PATH, json_body=fixture_json("openaire", "research_products.json"))
    router.reply("/article.pdf", body=PDF)
    assert _provider(router).fetch(REQUEST) == FullText(PDF, "open", "openaire")
    query, download = router.requests
    assert query.url.host == "api.openaire.eu"
    assert dict(query.url.params) == {"pid": DOI, "type": "publication", "pageSize": "10"}
    assert download.url.path == "/article.pdf"


@pytest.mark.parametrize(
    "pages",
    [
        [["A different article", "https://doi.org/10.1234/other"], ["References", DOI]],
        [["A different article"], ["References", f"[1] {TITLE} {DOI}"]],
        [["Supplementary Material for", TITLE, DOI]],
    ],
)
def test_unverified_pdf_falls_through_to_next_open_candidate(pages):
    router = Router().reply(PATH, json_body=fixture_json("openaire", "research_products.json"))
    router.reply("/article.pdf", body=make_pdf(pages)).reply("/landing", body=PDF)
    assert _provider(router).fetch(REQUEST) == FullText(PDF, "open", "openaire")
    assert [item.url.path for item in router.requests] == [PATH, "/article.pdf", "/landing"]


@pytest.mark.parametrize("body", [b"<html>", b"null", b"[]"])
def test_invalid_json_raises_schema_changed(body):
    with pytest.raises(SchemaChanged, match="OpenAIRE"):
        _provider(Router().reply(PATH, body=body)).fetch(REQUEST)


def test_wrong_result_shape_raises_schema_changed():
    router = Router().reply(PATH, json_body=fixture_json("openaire", "bad_response.json"))
    with pytest.raises(SchemaChanged, match="results"):
        _provider(router).fetch(REQUEST)


def test_404_and_missing_doi_return_none():
    router = Router().reply(PATH, 404)
    provider = _provider(router)
    assert provider.fetch(FullTextRequest("P", TITLE, ())) is None
    assert not router.requests
    assert provider.fetch(REQUEST) is None
