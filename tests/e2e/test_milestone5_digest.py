import json
from dataclasses import replace

import pytest

from litgleaner.adapters.feishu.card import MAX_CARD_BYTES, FeishuCardRenderer
from litgleaner.application import digest_metadata
from litgleaner.application.cards import build_card, card_from_dict
from litgleaner.application.inbound import apply_click
from litgleaner.application.library import paper_states, record_action
from litgleaner.application.stages.publish import PublishStage, digest_view
from litgleaner.application.stages.select import SelectStage, _candidates
from litgleaner.domain.errors import PermanentError
from litgleaner.domain.goal_links import GoalLink
from litgleaner.domain.library import CardAction, decode_action
from litgleaner.domain.routing import Route
from litgleaner.ports.inbound import CardClick
from tests.e2e.conftest import paper


def _populate(harness, count=1):
    harness.write_papers([paper(f"Paper {index}", 5) for index in range(count)])
    assert harness.run().ok
    return harness.ctx.store.judgments.papers_with_scores()


def _review_route(harness):
    route = Route(
        id="weekly-review", topic="*", channel="me", schedule="weekly mon 09:00", kind="review"
    )
    harness.ctx = replace(harness.ctx, routes=(route,))
    return route


def test_later_callback_queues_reading_once_without_library_save(harness):
    [paper_id] = _populate(harness)
    action = decode_action({"a": "later", "p": paper_id})
    assert action == CardAction("queue_for_later", paper_id)
    assert record_action(harness.ctx, action, channel="me", external_id="later-1")
    state = harness.ctx.store.reader.get_state(paper_id)
    assert state.status == "queued"
    harness.clock.advance(days=1)
    assert not record_action(harness.ctx, action, channel="me", external_id="later-1")
    assert harness.ctx.store.reader.get_state(paper_id) == state
    assert harness.ctx.store.feedback.pending_saves("library") == ()
    assert paper_states(harness.ctx, [paper_id]) == {paper_id: "queued"}


def test_private_card_contains_later_and_access_and_model_labels(harness):
    _populate(harness)
    push = harness.ctx.store.outputs.recent_pushes(1)[0]
    digest = harness.ctx.store.outputs.get_digest(push.digest_id)
    view = digest_view(harness.ctx, digest, harness.ctx.channels["me"])
    rendered = FeishuCardRenderer().render(view)
    assert "稍后读" in rendered.body
    assert "模型概括" in rendered.body
    assert any(label in rendered.body for label in ("开放获取", "需校园网访问", "暂无全文"))
    assert len(rendered.body.encode()) <= MAX_CARD_BYTES


def test_backlog_restricts_tiers_and_scales_limit_and_freezes_count(harness):
    ids = _populate(harness, 6)
    for paper_id in ids[:3]:
        harness.ctx.store.reader.set_state(paper_id, "queued", None, harness.ctx.now_iso())
    harness.clock.advance(days=1)
    harness.write_papers(
        [paper(f"Paper {index}", 5) for index in range(6)]
        + [paper(f"New {index}", 5) for index in range(6)]
    )
    route = replace_route(harness.ctx.routes[0], backlog_threshold=2, limit=5)
    harness.ctx = replace(harness.ctx, routes=(route,))
    assert harness.run().ok
    [sent] = harness.publisher().sent[-1:]
    assert "你还有 3 篇待读" in sent.body
    assert len([line for line in sent.body.splitlines() if line.startswith("[")]) == 3
    push = harness.ctx.store.outputs.recent_pushes(1)[0]
    for paper_id in ids[:3]:
        harness.ctx.store.reader.set_state(paper_id, "read", None, harness.ctx.now_iso())
    digest = harness.ctx.store.outputs.get_digest(push.digest_id)
    assert digest_view(harness.ctx, digest, harness.ctx.channels["me"]).backlog_count == 3


def replace_route(route, **changes):
    return route.model_copy(update=changes)


def test_review_sends_empty_week_fallback_once(harness):
    _review_route(harness)
    assert harness.run(only="select").ok
    assert harness.run(only="publish").ok
    [sent] = harness.publisher().sent
    assert "本周" in sent.body and "0" in sent.body
    assert harness.run(only="select").ok
    assert harness.run(only="publish").ok
    assert len(harness.publisher().sent) == 1
    assert harness.llm_calls("review") == 0


def test_review_recovers_overdue_queued_must_read_without_new_candidates(harness):
    [paper_id] = _populate(harness)
    harness.ctx.store.reader.set_state(paper_id, "queued", None, harness.ctx.now_iso())
    harness.clock.advance(days=8)
    _review_route(harness)
    assert harness.run(only="select").ok
    assert harness.run(only="publish").ok
    assert "Paper 0" in harness.publisher().sent[-1].body
    push = harness.ctx.store.outputs.recent_pushes(1)[0]
    digest = harness.ctx.store.outputs.get_digest(push.digest_id)
    view = digest_view(harness.ctx, digest, harness.ctx.channels["me"])
    assert view.kind == "review" and view.review.overdue_ids == (paper_id,)
    assert card_from_dict(push.card).paper_id == paper_id


def test_review_configuration_is_optional_and_accepted(harness):
    harness.edit_yaml(
        "llm.yaml",
        lambda data: data["tasks"].update(
            review={"provider": "main", "model": "cheap", "prompt": "review"}
        ),
    )
    harness.rebuild()
    assert "review" in harness.ctx.llm.routes
    _populate(harness)
    harness.llm.overrides["review"] = {
        "statements": [{"text": "虚构结论", "paper_ids": ["not-in-input"]}]
    }
    _review_route(harness)
    assert harness.run(only="select").ok
    assert harness.run(only="publish").ok
    body = harness.publisher().sent[-1].body
    assert "虚构结论" not in body
    assert "本周" in body
    assert harness.llm_calls("review") == 1
    assert json.loads(harness.llm.calls[-1].user.split("\n", 1)[1].rsplit("\n", 1)[0])


def test_later_inbound_authorizes_callback_and_keeps_doi_and_save_available(harness):
    [paper_id] = _populate(harness)
    push = next(
        p
        for p in harness.ctx.store.outputs.recent_pushes(10)
        if harness.ctx.store.outputs.get_digest(p.digest_id).channel == "me"
    )
    click = CardClick(
        CardAction("queue_for_later", paper_id, push.digest_id), "owner", "later", "m"
    )
    assert apply_click(harness.ctx, click, {"me": frozenset({"someone-else"})}) is None
    assert harness.ctx.store.reader.get_state(paper_id) is None
    rendered = apply_click(harness.ctx, click, {"me": frozenset({"owner"})})
    assert rendered is not None
    view = digest_view(
        harness.ctx,
        harness.ctx.store.outputs.get_digest(push.digest_id),
        harness.ctx.channels["me"],
    )
    body = FeishuCardRenderer().render(view).body
    assert "稍后读" in body and "加入 Zotero" in body and "打开原文" in body
    assert harness.ctx.store.reader.get_state(paper_id).status == "queued"
    assert harness.ctx.store.feedback.pending_saves("test-library") == ()


def test_later_requeues_reading_with_position_but_does_not_downgrade_read(harness):
    [paper_id] = _populate(harness)
    for status in ("reading", "read"):
        harness.ctx.store.reader.set_state(paper_id, status, {"page": 3}, harness.ctx.now_iso())
        before = harness.ctx.store.reader.get_state(paper_id)
        record_action(harness.ctx, CardAction("queue_for_later", paper_id), channel="me")
        after = harness.ctx.store.reader.get_state(paper_id)
        assert after.position == before.position
        assert after.status == ("queued" if status == "reading" else "read")


def test_backlog_query_threshold_and_absent_must_read_tier(harness, monkeypatch):
    ids = _populate(harness, 2)
    for paper_id in ids:
        harness.ctx.store.reader.set_state(paper_id, "queued", None, harness.ctx.now_iso())
    queries = []
    monkeypatch.setattr(
        harness.ctx.store.judgments, "rank_candidates", lambda q: queries.append(q) or ()
    )
    topic = harness.ctx.topics["alpha-topic"]
    base = harness.ctx.routes[0]
    _candidates(harness.ctx, replace_route(base, backlog_threshold=2), topic)
    assert queries[-1].tiers == base.tiers and queries[-1].limit == 5
    _candidates(harness.ctx, replace_route(base, backlog_threshold=1), topic)
    assert queries[-1].tiers == ("must_read",) and queries[-1].limit == 3
    _candidates(harness.ctx, replace_route(base, backlog_threshold=1, tiers=("digest",)), topic)
    assert queries[-1].tiers == ("digest",) and queries[-1].limit == 3


def _configure_review(harness):
    harness.edit_yaml(
        "llm.yaml",
        lambda data: data["tasks"].update(
            review={"provider": "main", "model": "cheap", "prompt": "review"}
        ),
    )
    harness.rebuild()


def test_review_drops_mixed_unknown_citations_and_preserves_valid_statements(harness):
    _configure_review(harness)
    [paper_id] = _populate(harness)
    harness.llm.overrides["review"] = {
        "statements": [
            {"text": "真实进展", "paper_ids": [paper_id]},
            {"text": "混合虚构", "paper_ids": [paper_id, "unknown"]},
        ]
    }
    _review_route(harness)
    assert harness.run(only="select").ok
    assert harness.run(only="publish").ok
    body = harness.publisher().sent[-1].body
    assert "真实进展" in body and "混合虚构" not in body
    assert "本周推送 1 篇，已读 0 篇" in body


def test_review_retry_after_database_failure_reuses_paid_summary(harness, monkeypatch):
    _configure_review(harness)
    [paper_id] = _populate(harness)
    harness.llm.overrides["review"] = {"statements": [{"text": "进展", "paper_ids": [paper_id]}]}
    _review_route(harness)
    [job] = SelectStage().plan(harness.ctx)
    create = harness.ctx.store.outputs.create_digest

    def fail(*_args):
        raise OSError("simulated persistence failure")

    monkeypatch.setattr(harness.ctx.store.outputs, "create_digest", fail)
    with pytest.raises(OSError):
        SelectStage().process(harness.ctx, job.payload)
    assert harness.llm_calls("review") == 1
    monkeypatch.setattr(harness.ctx.store.outputs, "create_digest", create)
    SelectStage().process(harness.ctx, job.payload)
    assert harness.llm_calls("review") == 1
    assert harness.run(only="publish").ok
    assert "进展" in harness.publisher().sent[-1].body


def test_review_never_publishes_private_activity_to_public_binding(harness):
    [paper_id] = _populate(harness)
    harness.ctx.store.reader.set_state(paper_id, "queued", None, harness.ctx.now_iso())
    harness.clock.advance(days=8)
    _review_route(harness)
    assert harness.run(only="select").ok
    push = harness.ctx.store.outputs.recent_pushes(1)[0]
    digest = harness.ctx.store.outputs.get_digest(push.digest_id)
    binding = replace(harness.ctx.channels["me"], visibility="public")
    view = digest_view(harness.ctx, digest, binding)
    assert view.cards == () and view.review is None and view.backlog_count == 0
    harness.ctx = replace(harness.ctx, channels={"me": binding})
    with pytest.raises(PermanentError, match="私有"):
        PublishStage().process(harness.ctx, {"digest_id": digest.id, "channel": "me"})
    assert harness.ctx.store.outputs.delivery_status(digest.id, "me") == "pending"
    assert digest_metadata.load(harness.ctx, digest.id).kind == "review"


def test_public_review_route_is_not_selected(harness):
    route = _review_route(harness).model_copy(update={"channel": "web"})
    harness.ctx = replace(harness.ctx, routes=(route,))
    assert tuple(SelectStage().plan(harness.ctx)) == ()


def test_build_card_serializes_goal_text_and_verified_one_based_quotes(harness):
    [paper_id] = _populate(harness)
    [scored] = harness.ctx.store.judgments.scored_for_paper(paper_id)
    assessment = replace(
        scored.assessment,
        evidence={
            "verified": {"quote": "Author evidence", "verified": True, "page": 0},
            "unverified": {"quote": "Must not be shown", "verified": False, "page": 3},
        },
        goal_links=(
            GoalLink(
                goal_id="g1",
                reuse="Reuse the method",
                quote="Verified goal quote",
                page=2,
                verified=True,
            ),
            GoalLink(goal_id="removed", reuse="Must not show removed goal"),
        ),
    )
    data = build_card(
        harness.ctx, replace(scored, assessment=assessment), harness.ctx.rubrics["default"]
    )
    restored = card_from_dict(json.loads(json.dumps(data)))
    assert [(quote.quote, quote.page) for quote in restored.sourced_quotes] == [
        ("Verified goal quote", 3),
        ("Author evidence", 1),
    ]
    assert restored.goal_links[0].goal_text == "alpha goal"
    assert len(restored.goal_links) == 1


@pytest.mark.parametrize(
    "license_basis,expected",
    [
        ("open", "oa"),
        ("subscribed", "campus"),
        ("user_supplied", "missing"),
        (None, "missing"),
    ],
)
def test_fulltext_access_uses_declared_license_not_provider(harness, license_basis, expected):
    [paper_id] = _populate(harness)
    state = harness.ctx.store.papers.get_fulltext(paper_id)
    harness.ctx.store.papers.save_fulltext(
        replace(state, license_basis=license_basis), harness.ctx.now_iso()
    )
    [scored] = harness.ctx.store.judgments.scored_for_paper(paper_id)
    data = build_card(harness.ctx, scored, harness.ctx.rubrics["default"])
    assert data["fulltext_access"] == expected
