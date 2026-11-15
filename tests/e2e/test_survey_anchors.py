"""锚点引用在预览、持久化和整个处理漏斗中保持一致。"""

from dataclasses import replace

from fastapi.testclient import TestClient

from litgleaner.application.pipeline import run_on_demand
from litgleaner.application.survey import preview, queue, status
from litgleaner.domain.paper import SourceRecord
from litgleaner.domain.query import HistoricalCitations
from litgleaner.domain.survey import SurveyCandidate, SurveySettings
from litgleaner.domain.topic import TopicQuery, TopicSeeds
from litgleaner.ports.source import FetchResult
from litgleaner.server.app import create_app
from litgleaner.server.security import LocalSecurity
from tests.e2e.conftest import Harness


class AnchorSource:
    name = "offline"
    capabilities = frozenset({HistoricalCitations})

    def fetch(self, query, cursor):
        return FetchResult(
            (
                SourceRecord(title="A novel method [[level:5]]", doi="10.1000/anchored"),
                SourceRecord(title="unrelated work", doi="10.1000/rejected"),
            ),
            None,
        )


def test_citation_only_candidate_survives_preview_and_downstream_with_unresolved_anchor(
    harness: Harness,
):
    ctx = harness.ctx
    topic = ctx.topics["alpha-topic"].model_copy(
        update={
            "query": TopicQuery(include=("dataset",), anchors=("dataset",), exclude=("unrelated",)),
            "seeds": TopicSeeds(anchor_dois=("10.1000/anchor",)),
        }
    )
    ctx = replace(
        ctx,
        topics={topic.id: topic},
        sources={"offline": AnchorSource()},
        settings=replace(ctx.settings, survey=SurveySettings(rounds=1)),
    )
    plan = preview(ctx, topic.id)
    assert plan.triage_calls == 1 and plan.locally_rejected == 1
    assert len(plan.candidates) == 1 and plan.candidates[0].match.kind == "cites_anchor"
    assert ctx.store.stats()["paper"] == harness.llm_calls() == 0
    run = queue(ctx, topic.id, plan.id)
    assert run_on_demand(ctx).ok
    result = status(ctx, topic.id, run.run_id).rounds[0]
    assert result.passed == 1 and harness.llm_calls("extract") == 1
    citing = ctx.store.citations.outgoing(result.paper_ids[0])
    assert citing and citing[0].cited_aliases[0].value == "10.1000/anchor"
    assert citing[0].cited_paper_id is None


def test_old_candidate_without_match_can_still_be_loaded():
    candidate = SurveyCandidate.model_validate(
        {
            "key": "old",
            "record": {"title": "Old title"},
            "sources": [],
            "modes": [],
        }
    )
    assert candidate.match is None


def test_preview_api_serializes_structured_match_and_rejection_count(harness: Harness):
    topic = harness.ctx.topics["alpha-topic"].model_copy(
        update={
            "query": TopicQuery(include=("dataset",), anchors=("dataset",), exclude=("unrelated",)),
            "seeds": TopicSeeds(anchor_dois=("10.1000/anchor",)),
        }
    )
    ctx = replace(harness.ctx, topics={topic.id: topic}, sources={"offline": AnchorSource()})
    app = create_app(ctx, LocalSecurity(48139, launch_token="anchor-test"), None)
    with TestClient(app, base_url="http://127.0.0.1:48139") as client:
        client.get("/launch", params={"token": "anchor-test"})
        csrf = {"X-CSRF-Token": client.get("/api/session").json()["csrf_token"]}
        response = client.post(f"/api/topics/{topic.id}/survey/preview", json={}, headers=csrf)
    assert response.status_code == 200
    payload = response.json()
    assert payload["locally_rejected"] == 1
    assert len(payload["candidates"]) == 1
    assert payload["candidates"][0]["match"] == {"kind": "cites_anchor", "terms": []}
    assert harness.llm_calls() == 0
