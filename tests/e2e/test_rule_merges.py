import pytest

from litgleaner.application import merge_rules
from tests.e2e.conftest import Harness, extraction_answer, paper
from tests.e2e.test_guidance_api import _client


def _concepts(*names: str) -> dict:
    return {
        **extraction_answer(),
        "key_concepts": [
            {"name": n, "role": "core", "kind": "method", "definition": None, "page": 0}
            for n in names
        ],
    }


@pytest.fixture
def ruled(harness: Harness):
    harness.write_papers([paper("Linear probe baseline", 5), paper("Linear probes revisited", 5)])
    harness.llm.overrides["extract"] = _concepts("Linear probe", "Linear probes")
    assert harness.run().ok
    with _client(harness) as client:
        yield harness, client


def _id(client, name: str) -> str:
    items = client.get("/api/knowledge/concepts", params={"q": name}).json()["items"]
    return next(i["concept"]["id"] for i in items if i["concept"]["name"] == name)


def test_registration_proposes_rule_candidate_shown_only_when_personal(ruled):
    harness, client = ruled
    single, plural = _id(client, "Linear probe"), _id(client, "Linear probes")
    [merge] = harness.ctx.store.concept_links.merges()
    assert (merge.source, merge.guide_id) == ("rule", None)
    assert {merge.concept_a, merge.concept_b} == {single, plural}
    assert client.get("/api/knowledge/merges").json() == []
    client.post(f"/api/knowledge/concepts/{plural}/stance", json={"stance": "track"})
    [view] = client.get("/api/knowledge/merges").json()
    assert view["source"] == "rule" and view["reason"] == "写法只差连字符、复数或末尾括号里的缩写"
    detail = client.get(f"/api/knowledge/concepts/{plural}/personal").json()
    assert [m["merge_id"] for m in detail["merges"]] == [view["merge_id"]]


def test_decided_pairs_are_not_proposed_again(ruled):
    harness, client = ruled
    [merge] = harness.ctx.store.concept_links.merges()
    client.post("/api/knowledge/decisions", json={"target": merge.id, "decision": "rejected"})
    ids = [_id(client, "Linear probe"), _id(client, "Linear probes")]
    with harness.ctx.store.atomic():
        assert merge_rules.propose(harness.ctx, ids, harness.ctx.now_iso()) == 0
    assert len(harness.ctx.store.concept_links.merges()) == 1
    assert client.get("/api/knowledge/merges").json() == []
