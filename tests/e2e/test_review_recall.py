from dataclasses import replace

import pytest

from litgleaner.application.export import mine
from tests.e2e.conftest import extraction_answer, paper
from tests.e2e.test_guidance_api import _client, _enable
from tests.e2e.test_personal_knowledge_api import _CONCEPTS, _ids


@pytest.fixture
def kb(harness):
    _enable(harness)
    harness.write_papers([paper("Recall paper", 5)])
    harness.llm.overrides["extract"] = {**extraction_answer(), "key_concepts": _CONCEPTS}
    assert harness.run().ok
    cid = harness.ctx.store.knowledge.resolve("problem").id
    paper_id = harness.ctx.store.knowledge.occurrences(cid)[0].paper_id
    with _client(harness) as client:
        yield harness, client, paper_id


def _due(kb):
    harness, client, paper_id = kb
    client.post(f"/api/papers/{paper_id}/open")
    cid = _ids(client, "problem")
    client.post(f"/api/knowledge/concepts/{cid}/stance", json={"stance": "track"})
    harness.clock.advance(days=1)
    [item] = client.get("/api/knowledge/review").json()["items"]
    return harness, client, cid, item


def _save(client, cid, item, text="这是我对问题的解释。"):
    result = client.post(
        f"/api/knowledge/concepts/{cid}/recall",
        json={"text": text, "review_key": item["review_key"]},
    )
    assert result.status_code == 201, result.text
    return result.json()


def test_recall_persists_without_model_and_restores_in_review_session(kb):
    harness, client, cid, item = _due(kb)
    before = harness.llm_calls("evaluate")
    saved = _save(client, cid, item)
    assert saved["card"]["text"] == "这是我对问题的解释。"
    assert saved["evaluation"] is None and saved["evaluation_state"] == "none"
    assert _save(client, cid, item)["card"]["id"] == saved["card"]["id"]
    [restored] = client.get("/api/knowledge/review").json()["items"]
    assert restored["recall"]["card"]["id"] == saved["card"]["id"]
    assert restored["prompt"]["reference"] == "author"
    assert harness.llm_calls("evaluate") == before
    detail = client.get(f"/api/knowledge/concepts/{cid}/personal").json()
    assert detail["answers"][0]["text"] == saved["card"]["text"]
    assert detail["answers"][0]["is_recall"]


def test_recall_evaluation_then_self_rating_is_saved_exactly_once(kb):
    harness, client, cid, item = _due(kb)
    saved = _save(client, cid, item)
    card_id = saved["card"]["id"]
    url = f"/api/knowledge/recalls/{card_id}"
    assert client.post(url + "/evaluate").status_code == 202
    assert client.post(url + "/evaluate").status_code == 202
    assert harness.run(only="evaluate").ok
    view = client.get(url).json()
    assert view["evaluation"]["overall"] == "correct"
    assert harness.llm_calls("evaluate") == 1
    detail = client.get(f"/api/knowledge/concepts/{cid}/personal").json()
    assert detail["mastery"]["level"] == 2
    assert client.get("/api/knowledge/summary").json()["due"] == 1
    [restored] = client.get("/api/knowledge/review").json()["items"]
    assert restored["recall"]["card"]["id"] == card_id
    rated = client.post(
        f"/api/knowledge/concepts/{cid}/review",
        json={"rating": "remembered", "card_id": card_id},
    )
    assert rated.status_code == 200, rated.text
    assert rated.json()["reviews"] == 1
    repeated = client.post(
        f"/api/knowledge/concepts/{cid}/review",
        json={"rating": "remembered", "card_id": card_id},
    )
    assert repeated.status_code == 200
    assert repeated.json()["reviews"] == 1
    assert client.get("/api/knowledge/review").json()["items"] == []


def test_wrong_recall_cannot_raise_mastery(kb):
    harness, client, cid, item = _due(kb)
    saved = _save(client, cid, item, "[[wrong]] 我理解错了。")
    card_id = saved["card"]["id"]
    assert client.post(f"/api/knowledge/recalls/{card_id}/evaluate").status_code == 202
    assert harness.run(only="evaluate").ok
    view = client.get(f"/api/knowledge/recalls/{card_id}").json()
    assert view["evaluation"]["verdicts"][0]["verdict"] == "misunderstood"
    assert client.get(f"/api/knowledge/concepts/{cid}/personal").json()["mastery"]["level"] == 1


def test_override_finishes_pending_recall_and_revisions_keep_user_text(kb):
    _, client, cid, item = _due(kb)
    first = _save(client, cid, item)
    second = _save(client, cid, item, "修订后的回忆。")
    assert second["card"]["revision"] == 2
    assert (
        client.get(f"/api/knowledge/recalls/{first['card']['id']}").json()["card"]["text"]
        == first["card"]["text"]
    )
    client.post(f"/api/knowledge/concepts/{cid}/level", json={"level": 2})
    assert client.get("/api/knowledge/review").json()["items"] == []


def test_recognition_keeps_actual_question_without_claiming_explanation_mastery(kb):
    harness, client, cid, _ = _due(kb)
    client.post(f"/api/knowledge/concepts/{cid}/review", json={"rating": "remembered"})
    harness.clock.advance(days=3)
    [item] = client.get("/api/knowledge/review").json()["items"]
    assert item["prompt"]["form"] == "recognize"
    saved = _save(client, cid, item, "problem")
    question = saved["card"]["review_question"]
    assert question["form"] == "recognize"
    assert item["prompt"]["prompt"] in question["text"]
    card_id = saved["card"]["id"]
    client.post(f"/api/knowledge/recalls/{card_id}/evaluate")
    assert harness.run(only="evaluate").ok
    assert (
        client.get(f"/api/knowledge/recalls/{card_id}").json()["evaluation"]["overall"] == "correct"
    )
    assert client.get(f"/api/knowledge/concepts/{cid}/personal").json()["mastery"]["level"] == 1
    events = harness.ctx.store.learning.events((cid,))[cid]
    assert not any(event.kind == "evaluation" for event in events)
    files = {f.name: f.content.decode() for f in mine(harness.ctx) if f.name.endswith(".md")}
    assert any(
        "下面这段定义说的是哪个概念？" in text
        and "We study the" in text
        and "problem" in text
        and "请用自己的话解释" not in text
        for name, text in files.items()
        if name.startswith("papers/")
    )


def test_recall_budget_wait_does_not_lose_text_or_call_model(kb):
    harness, client, cid, item = _due(kb)
    saved = _save(client, cid, item)
    object.__setattr__(harness.ctx, "llm", replace(harness.ctx.llm, daily_budget_usd=0))
    card_id = saved["card"]["id"]
    response = client.post(f"/api/knowledge/recalls/{card_id}/evaluate")
    assert response.status_code == 202
    assert response.json()["evaluation_state"] == "budget_exceeded"
    harness.run(only="evaluate")
    assert harness.llm_calls("evaluate") == 0
    assert (
        client.get(f"/api/knowledge/recalls/{card_id}").json()["card"]["text"]
        == saved["card"]["text"]
    )


def test_unverified_evaluation_citations_are_removed(kb):
    harness, client, cid, item = _due(kb)
    saved = _save(client, cid, item)
    invalid = [{"page": 0, "quote": "A made-up sentence absent from the paper."}]
    harness.llm.overrides["evaluate"] = {
        "overall": "correct",
        "verdicts": [
            {"concept_id": cid, "verdict": "correct", "comment": "对", "citations": invalid}
        ],
        "reference": {"text": "模型参考", "citations": invalid},
        "advice": "",
    }
    card_id = saved["card"]["id"]
    client.post(f"/api/knowledge/recalls/{card_id}/evaluate")
    assert harness.run(only="evaluate").ok
    evaluation = client.get(f"/api/knowledge/recalls/{card_id}").json()["evaluation"]
    assert evaluation["verdicts"][0]["citations"] == []
    assert evaluation["reference"]["citations"] == [] and evaluation["reference"]["inference"]


@pytest.mark.parametrize("text", ["", "   ", "x" * 2001])
def test_invalid_recall_is_rejected_without_writing(kb, text):
    _, client, cid, item = _due(kb)
    response = client.post(
        f"/api/knowledge/concepts/{cid}/recall",
        json={"text": text, "review_key": item["review_key"]},
    )
    assert response.status_code == 422
    [restored] = client.get("/api/knowledge/review").json()["items"]
    assert restored["recall"] is None


def test_stale_review_key_and_unrelated_card_cannot_be_submitted(kb):
    _, client, cid, _ = _due(kb)
    response = client.post(
        f"/api/knowledge/concepts/{cid}/recall", json={"text": "回忆", "review_key": "stale"}
    )
    assert response.status_code == 422
    response = client.post(
        f"/api/knowledge/concepts/{cid}/review",
        json={"rating": "remembered", "card_id": "missing"},
    )
    assert response.status_code == 404
