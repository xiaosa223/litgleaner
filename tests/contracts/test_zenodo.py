import pytest
from tests.helpers.http import Router, fixture_json, public_resolver

from litgleaner.adapters.fulltext.zenodo import ZenodoFullText
from litgleaner.domain.errors import ConfigError, SchemaChanged
from litgleaner.domain.identity import Alias
from litgleaner.ports.fulltext import FullText, FullTextRequest

RECORD = "/api/records/123456"
OPEN = fixture_json("zenodo", "open_record.json")
PDF = b"%PDF-1.5\nbody"
DOI = Alias("doi", "10.5281/ZeNoDo.123456")


def zenodo(router: Router, **options) -> ZenodoFullText:
    return ZenodoFullText(
        {"min_interval_seconds": 0, **options},
        transport=router.transport,
        resolver=public_resolver,
    )


def request(*aliases: Alias) -> FullTextRequest:
    return FullTextRequest("P", "Paper", aliases)


def test_downloads_pdf_from_record_and_prefers_content_link():
    router = Router().reply(RECORD, json_body=OPEN).reply("/files/paper-content", body=PDF)
    found = zenodo(router, base_url="https://records.example.org").fetch(
        request(Alias("doi", "10.1234/unrelated"), DOI)
    )
    assert found == FullText(PDF, "open", "zenodo")
    assert [(call.method, str(call.url)) for call in router.requests] == [
        ("GET", f"https://records.example.org{RECORD}"),
        ("GET", "https://zenodo.org/files/paper-content"),
    ]


@pytest.mark.parametrize("max_links", [1, 2])
def test_non_pdf_download_falls_through_within_link_limit(max_links: int):
    router = (
        Router()
        .reply(RECORD, json_body=OPEN)
        .reply("/files/paper-content", body=b"<html>Landing page</html>")
        .reply("/files/alternate.pdf", body=PDF)
    )
    found = zenodo(router, max_links=max_links).fetch(request(DOI))
    assert found == (FullText(PDF, "open", "zenodo") if max_links == 2 else None)
    assert [call.url.path for call in router.requests] == [
        RECORD,
        *["/files/paper-content", "/files/alternate.pdf"][:max_links],
    ]


@pytest.mark.parametrize("access", ["closed", "restricted"])
def test_non_public_records_do_not_request_files(access: str):
    record = fixture_json("zenodo", "restricted_record.json")
    record["metadata"]["access_right"] = access
    router = Router().reply(RECORD, json_body=record)
    assert zenodo(router).fetch(request(DOI)) is None
    assert [call.url.path for call in router.requests] == [RECORD]


@pytest.mark.parametrize("aliases", [(), (Alias("doi", "10.5281/zenodo.123456.extra"),)])
def test_without_a_matching_doi_makes_no_requests(aliases: tuple[Alias, ...]):
    router = Router()
    assert zenodo(router).fetch(request(*aliases)) is None
    assert router.requests == []


@pytest.mark.parametrize("status", [404, 410])
def test_missing_records_return_none(status: int):
    router = Router().reply(RECORD, status)
    assert zenodo(router).fetch(request(DOI)) is None


@pytest.mark.parametrize("body", [b"null", b"[]", b"<html>"])
def test_invalid_record_response_is_a_schema_change(body: bytes):
    router = Router().reply(RECORD, body=body)
    with pytest.raises(SchemaChanged, match="Zenodo"):
        zenodo(router).fetch(request(DOI))


def test_invalid_link_limit_is_a_config_error():
    with pytest.raises(ConfigError, match="max_links"):
        zenodo(Router(), max_links=0)
