from dataclasses import replace

from fastapi.testclient import TestClient

from litgleaner.application import reader
from litgleaner.application.topics import activate_topic
from litgleaner.domain.rubric import ScoreResult
from litgleaner.ports.store import NewAssessment
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.e2e.conftest import Harness
from tests.e2e.test_catalog import _add, _push


def _score(h: Harness, paper_id: str, topic_id: str, value: int) -> None:
    topic = h.ctx.topics[topic_id]
    rubric = h.ctx.rubrics[topic.rubric]
    db = h.ctx.store.judgments
    policy = h.ctx.rubric_policy_hash(rubric)
    assessment = NewAssessment(
        paper_id,
        topic_id,
        topic.topic_hash,
        rubric.semantic_hash,
        str(value),
        {},
        {},
        True,
        "model",
        "v1",
    )
    db.insert_assessment(assessment, h.ctx.now_iso())
    (row_id,) = db.unscored_assessments(topic_id, rubric.semantic_hash, policy)
    db.save_score(row_id, policy, ScoreResult(value, "must_read", False, False), h.ctx.now_iso())


def test_rank_current_topic_before_status_deduplication_and_pagination(harness: Harness):
    h = harness
    alpha = h.ctx.topics["alpha-topic"]
    beta = alpha.model_copy(update={"id": "beta", "name": "Beta"})
    h.ctx = replace(h.ctx, topics={alpha.id: alpha, beta.id: beta})
    activate_topic(h.ctx, beta.id)
    shared, top, old, tied = (_add(h, title) for title in ("Shared", "Top", "Old", "Tied"))
    _push(h, shared, alpha.id, "one")
    _push(h, old, alpha.id, "old")
    _score(h, shared, alpha.id, 72)
    _score(h, shared, beta.id, 98)
    _score(h, top, alpha.id, 91)
    h.clock.advance(seconds=1)
    _score(h, tied, alpha.id, 91)
    reader.set_reading_state(h.ctx, shared, "reading", None)
    client = TestClient(create_app(h.ctx, LocalSecurity(48126, launch_token="t"), None),
                        base_url="http://127.0.0.1:48126")  # fmt: skip
    client.get("/launch", params={"token": "t"}, follow_redirects=False)
    inbox = client.get("/api/inbox", params={"fresh_only": True, "limit": 1}).json()
    assert [(r["title"], r["score"]) for r in inbox["recommended"]] == [("Tied", 91)]
    assert inbox["recommendation_total"] == 3
    assert inbox["recommendation_counts"] == {alpha.id: 4, beta.id: 1}
    assert [(r["title"], r["score"]) for r in inbox["reading"]] == [("Shared", 98)]
    url = "/api/recommendations"
    page = client.get(url, params={"topic_id": alpha.id, "limit": 2, "offset": 2}).json()
    assert page["total"] == 4
    assert [(r["title"], r["score"]) for r in page["items"]] == [("Shared", 72), ("Old", None)]
    (beta_row,) = client.get(url, params={"topic_id": beta.id}).json()["items"]
    assert (beta_row["title"], beta_row["score"]) == ("Shared", 98)
    assert client.get(url, params={"limit": 0}).status_code == 422


def test_equal_score_and_time_use_stable_paper_id_order(harness: Harness):
    ids = [_add(harness, title) for title in ("A", "B", "C")]
    for paper_id in reversed(ids):
        _score(harness, paper_id, "alpha-topic", 91)
    assert [item.paper_id for item in reader.inbox(harness.ctx).recommended] == sorted(ids)
