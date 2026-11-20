"""回放 2026-11-20 对 OpenAlex /sources 的真实小探测（4 个 ISSN）。"""

import httpx
import pytest
from tests.helpers.http import Router, fixture_json

from litgleaner.adapters.sources.openalex_venues import OpenAlexVenues
from litgleaner.domain.errors import RateLimited, SchemaChanged

FETCHED = "2026-11-20T00:00:00+00:00"
ISSNS = ("0028-0836", "0162-8828", "1474-1776", "2041-1723")


def directory(router, **kwargs):
    return OpenAlexVenues({"min_interval_seconds": 0}, transport=router.transport, **kwargs)


def test_lookup_maps_recorded_sources_and_sends_one_filtered_request():
    router = Router().reply("/sources", json_body=fixture_json("openalex", "sources_issn.json"))
    records = directory(router, contact_email="me@example.org").lookup(ISSNS, FETCHED)
    params = router.params()
    assert params["filter"] == "issn:" + "|".join(ISSNS)
    assert params["per_page"] == "100" and params["mailto"] == "me@example.org"
    assert "summary_stats" in params["select"] and "is_core" in params["select"]
    assert "authorization" not in router.requests[0].headers
    by_issn = {item.issn_l: item for item in records}
    assert set(by_issn) == set(ISSNS)
    nature = by_issn["0028-0836"]
    assert nature.issns == ("0028-0836", "1476-4687")
    assert (nature.display_name, nature.publisher) == ("Nature", "Nature Portfolio")
    assert (nature.is_in_doaj, nature.is_core) == (False, True)
    assert (nature.h_index, nature.two_year_mean_citedness) == (1981, 21.53)
    assert nature.source == "OpenAlex" and nature.fetched_at == FETCHED
    assert by_issn["2041-1723"].is_in_doaj is True


def test_api_key_goes_in_header_not_url():
    router = Router().reply("/sources", json_body={"results": []})
    assert directory(router, api_key="secret-key").lookup(ISSNS[:1], FETCHED) == ()
    request = router.requests[0]
    assert request.headers["authorization"] == "Bearer secret-key"
    assert "secret-key" not in str(request.url)


def test_batch_size_is_enforced_and_empty_input_sends_nothing():
    router = Router().reply("/sources", json_body={"results": []})
    venues = directory(router)
    assert venues.batch_size == 50
    assert venues.lookup((), FETCHED) == ()
    with pytest.raises(ValueError, match="50"):
        venues.lookup(tuple(f"0000-{index:04d}" for index in range(51)), FETCHED)
    assert router.requests == []


def test_malformed_items_are_skipped_and_missing_results_is_a_schema_change():
    items = [
        {"issn_l": "1234-5678", "issn": ["1234-5678"]},
        {"issn_l": None},
        "not a source",
        {
            "issn_l": "2041-1723",
            "issn": ["2041-1723"],
            "summary_stats": {"h_index": "high", "2yr_mean_citedness": True},
        },
    ]
    router = Router().reply("/sources", json_body={"results": items})
    (only,) = directory(router).lookup(("2041-1723",), FETCHED)
    assert only.issn_l == "2041-1723" and only.h_index is None
    assert only.two_year_mean_citedness is None
    with pytest.raises(SchemaChanged):
        directory(Router().reply("/sources", json_body={"meta": {}})).lookup(ISSNS, FETCHED)


def test_rate_limit_is_reported_as_unified_error(monkeypatch):
    monkeypatch.setattr("litgleaner.adapters.common.http._pause", lambda _seconds: None)
    router = Router().on(
        "/sources", lambda _r: httpx.Response(429, headers={"Retry-After": "3600"})
    )
    with pytest.raises(RateLimited):
        directory(router).lookup(ISSNS, FETCHED)
