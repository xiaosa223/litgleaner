from dataclasses import replace

import pytest
from typer.testing import CliRunner

from litgleaner.application import topic_draft
from litgleaner.application.stages.discover import resolve_record
from litgleaner.application.topics import activate_topic
from litgleaner.cli import app
from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.paper import SourceRecord
from litgleaner.domain.topic import TopicQuery
from litgleaner.domain.venues import VenueCatalog, VenueEntry
from litgleaner.ports.seed_library import SeedEntry
from litgleaner.ports.store import JobSpec
from tests.contracts.test_zotero_local import FakeZotero
from tests.e2e.test_topic_draft_api import UI, _with_draft_route

TOPIC = "alpha-topic"


def test_empty_query_activation_is_rejected_without_state_change(harness, monkeypatch):
    topic = harness.ctx.topics[TOPIC].model_copy(update={"query": TopicQuery()})
    ctx = replace(harness.ctx, topics={TOPIC: topic})
    before = ctx.store.judgments.get_topic_state(TOPIC)
    with pytest.raises(InvalidRequest, match="topic_query_missing"):
        activate_topic(ctx, TOPIC)
    assert ctx.store.judgments.get_topic_state(TOPIC) == before
    monkeypatch.setattr("litgleaner.cli._context", lambda _: ctx)
    result = CliRunner().invoke(app, ["topic", "activate", TOPIC])
    assert result.exit_code != 0 and "topic_query_missing" in result.output
    assert not isinstance(result.exception, InvalidRequest)


def test_settings_seed_update_normalizes_and_preserves_hash_and_comments(harness):
    path = harness.root / "config" / "topics" / f"{TOPIC}.yaml"
    original = "# Research notes\n" + path.read_text() + "\n# Keep this too\n"
    path.write_text(original)
    ui = UI(harness)
    before = harness.ctx.topics[TOPIC].topic_hash
    body = ui.client.get(f"/api/topics/{TOPIC}").json()
    profile = {key: body[key] for key in ("name", "background", "content", "goals")}
    profile.update(
        update_seeds=True,
        seed_dois=["https://doi.org/10.1000/ABC"],
        seed_collection="Research/Seeds",
    )
    response = ui.client.put(f"/api/topics/{TOPIC}/profile", json=profile)
    assert response.status_code == 200, response.text
    assert response.json()["changed"] is False
    detail = ui.client.get(f"/api/topics/{TOPIC}").json()
    assert detail["seed_dois"] == ["10.1000/abc"]
    assert detail["seed_collection"] == "Research/Seeds"
    assert ui.runtime.snapshot().topics[TOPIC].topic_hash == before
    assert "# Research notes" in path.read_text() and "# Keep this too" in path.read_text()
    assert path.with_suffix(".yaml.bak").read_text() == original
    # 前端直接发送 seed_dois / seed_collection 而不传 update_seeds 时，同样更新种子
    profile_without_flag = {key: body[key] for key in ("name", "background", "content", "goals")}
    profile_without_flag.update(seed_dois=["10.1000/def"], seed_collection=None)
    assert (
        ui.client.put(f"/api/topics/{TOPIC}/profile", json=profile_without_flag).status_code == 200
    )
    detail_after = ui.client.get(f"/api/topics/{TOPIC}").json()
    assert detail_after["seed_dois"] == ["10.1000/def"]
    assert detail_after["seed_collection"] is None
    profile["seed_dois"] = ["invalid"]
    response = ui.client.put(f"/api/topics/{TOPIC}/profile", json=profile)
    assert response.status_code == 422 and "anchor_doi_invalid" in response.text


def test_collection_seeds_and_venues_are_deterministic_without_llm(harness):
    class Reader:
        def read_collection(self, collection):
            assert collection == "Seeds"
            return (
                SeedEntry("Study", "Abstract", "10.1000/study", None, "Journal alias", "0378-5955"),
            )

    topic = harness.ctx.topics[TOPIC]
    topic = topic.model_copy(
        update={"seeds": topic.seeds.model_copy(update={"collection": "Seeds"})}
    )
    ctx = replace(
        harness.ctx,
        topics={TOPIC: topic},
        seed_reader=Reader(),
        venue_catalog=VenueCatalog(
            entries=(VenueEntry(name="Journal", aliases=("Journal alias",), issn="0378-5955"),)
        ),
        journal_sets={"target": ("Journal",)},
    )
    preview = topic_draft.preview(ctx, TOPIC)
    assert preview.seed_titles == ("Study",)
    assert preview.suggested_venues[0].venue == "Journal"
    assert preview.suggested_venues[0].count == 1
    assert preview.suggested_venues[0].matched_sets == ("target",)
    assert topic_draft.view(ctx, TOPIC).suggested_venues == preview.suggested_venues
    assert harness.llm_calls() == 0


def test_draft_cli_executes_and_reuses_saved_draft(harness, monkeypatch):
    harness.edit_yaml("llm.yaml", _with_draft_route)
    harness.rebuild()
    harness.ctx.store.jobs.enqueue(JobSpec("draft:unrelated", "draft", {}), harness.ctx.now_iso())
    monkeypatch.setattr("litgleaner.cli_shared.context_or_exit", lambda _: harness.ctx)
    config = str(harness.root / "config")
    result = CliRunner().invoke(app, ["topic", "draft", TOPIC, "--config", config])
    assert result.exit_code == 0, result.output
    assert "当前检索式" in result.output and "候选期刊" in result.output
    assert (harness.root / "config/topics/alpha-topic.draft.yaml").exists()
    assert harness.llm_calls("draft") == 1
    assert harness.ctx.store.jobs.get("draft:unrelated").status == "pending"
    result = CliRunner().invoke(app, ["topic", "draft", TOPIC, "--config", config])
    assert result.exit_code == 0, result.output
    assert harness.llm_calls("draft") == 1


def test_seed_merge_deduplicates_and_preserves_collection_metadata(harness):
    resolve_record(
        harness.ctx.store.papers,
        SourceRecord(title="Study", doi="10.1000/study"),
        harness.ctx.now_iso(),
    )

    class Reader:
        def read_collection(self, collection):
            return (
                SeedEntry("Study", "Abstract", "10.1000/study", None, "Journal", "0378-5955"),
                *(SeedEntry(f"Other {number}") for number in range(20)),
            )

    topic = harness.ctx.topics[TOPIC]
    topic = topic.model_copy(
        update={
            "seeds": topic.seeds.model_copy(
                update={"dois": ("10.1000/study", "10.1000/missing"), "collection": "Seeds"}
            )
        }
    )
    ctx = replace(harness.ctx, topics={TOPIC: topic}, seed_reader=Reader())
    preview = topic_draft.preview(ctx, TOPIC)
    assert len(preview.seed_titles) == topic_draft.MAX_SEEDS
    assert preview.seed_titles.count("Study") == 1
    assert preview.seeds_missing == ("10.1000/missing",)
    assert preview.suggested_venues[0].venue == "Journal"


def test_bootstrap_wires_configured_local_seed_reader(harness, tmp_path):
    zot = FakeZotero(tmp_path)
    item = zot.item("STUDY", title="Study", DOI="10.1000/study")
    zot.collection("Seeds", "SEEDS", (item,))

    def source(data):
        data["sources"]["seeds"] = {
            "adapter": "zotero",
            "optional_env": ["ZOTERO_API_KEY"],
            "options": {"data_dir": str(tmp_path)},
        }

    harness.edit_yaml("sources.yaml", source)
    harness.edit_yaml(
        f"topics/{TOPIC}.yaml", lambda data: data.update(seeds={"zotero_collection": "SEEDS"})
    )
    ctx = harness.rebuild()
    assert ctx.seed_reader is not None
    assert topic_draft.preview(ctx, TOPIC).seed_titles == ("Study",)
    assert harness.llm_calls() == 0
    zot.conn.close()
