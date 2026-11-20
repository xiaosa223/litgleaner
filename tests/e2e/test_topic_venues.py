from tests.e2e.conftest import paper
from tests.e2e.test_rubric_settings_api import TOPIC, _authenticate, _client


def test_topic_venue_summary_groups_relevant_papers_by_venue(harness):
    harness.write_papers(
        [
            paper("First", 4, venue="Example Journal", issn="2041-1723"),
            paper("Second", 4, venue="Example Journal", issn="2041-1723"),
            paper("Third", 4, venue="Other Venue"),
        ]
    )
    assert harness.run().ok
    with _client(harness, writable=False) as client:
        _authenticate(client)
        summary = client.get(f"/api/topics/{TOPIC}/survey/venues").json()
    assert summary["total"] == 3
    assert summary["items"][0] == {
        "name": "Example Journal",
        "count": 2,
        "tier": None,
        "preprint": False,
    }
    assert summary["items"][1]["name"] == "Other Venue"


def test_topic_venue_summary_rejects_unknown_topic(harness):
    with _client(harness, writable=False) as client:
        _authenticate(client)
        assert client.get("/api/topics/missing/survey/venues").status_code == 404
