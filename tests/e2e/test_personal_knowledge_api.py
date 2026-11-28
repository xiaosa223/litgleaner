import io
import zipfile

import pytest
from sqlalchemy import create_engine, text

from litgleaner.domain.knowledge import ConceptOccurrence
from litgleaner.infra.config import load_config
from tests.e2e.conftest import Harness, extraction_answer, paper
from tests.e2e.memory_helpers import add
from tests.e2e.test_guidance_api import _client

_CONCEPTS = [
    {
        "name": "problem",
        "role": "core",
        "kind": "method",
        "definition": "We study the problem.",
        "page": 0,
    },
    {"name": "works", "role": "prerequisite", "kind": "method", "definition": None, "page": 1},
]


@pytest.fixture
def kb(harness: Harness):
    harness.write_papers([paper("Personal One", 5)])
    harness.llm.overrides["extract"] = {**extraction_answer(), "key_concepts": _CONCEPTS}
    assert harness.run().ok
    with _client(harness) as client:
        item = client.get("/api/knowledge/concepts", params={"q": "problem"}).json()["items"][0]
        detail = client.get(f"/api/knowledge/concepts/{item['concept']['id']}").json()
        paper_id = detail["occurrences"][0]["occurrence"]["paper_id"]
        now = harness.ctx.now_iso()
        side = harness.ctx.store.knowledge.register("side note", None, now)
        harness.ctx.store.knowledge.add_occurrence(
            ConceptOccurrence(side.id, paper_id, "mentioned", None, 0, None, False, "h", "v", now)
        )
        yield harness, client, paper_id


def _ids(client, name: str) -> str:
    items = client.get("/api/knowledge/concepts", params={"q": name}).json()["items"]
    return next(i["concept"]["id"] for i in items if i["concept"]["name"] == name)


def _annotate_works(client, paper_id):
    response = client.post(
        f"/api/papers/{paper_id}/annotations",
        json={"kind": "note", "page": 1, "body": "Revisit this prerequisite."},
    )
    assert response.status_code == 201


def test_pending_only_lists_core_and_prerequisite_of_read_papers(kb):
    _, client, paper_id = kb
    assert client.get("/api/knowledge/pending").json()["items"] == []
    client.put(f"/api/papers/{paper_id}/reading", json={"status": "queued", "position": None})
    assert client.get("/api/knowledge/pending").json()["items"] == []
    client.put(f"/api/papers/{paper_id}/reading", json={"status": "reading", "position": None})
    assert client.get("/api/knowledge/pending").json()["items"] == []
    _annotate_works(client, paper_id)
    client.put(f"/api/papers/{paper_id}/reading", json={"status": "read", "position": None})
    page = client.get("/api/knowledge/pending").json()
    assert (page["papers"], page["concepts"]) == (1, 2)
    [group] = page["items"]
    assert [c["name"] for c in group["concepts"]] == ["problem", "works"]
    assert group["concepts"][0]["definition"]["quote"] == "We study the problem."
    assert group["concepts"][1]["definition"] is None
    mine = client.get("/api/knowledge/mine").json()
    assert mine["items"] == [] and mine["counts"]["pending"] == 2


def test_pending_recurrence_ranking_dismiss_all_and_historical_noise(kb):
    harness, client, paper_id = kb
    ctx = harness.ctx
    peer = add(harness, "Other Reading Paper")
    client.put(f"/api/papers/{peer}/reading", json={"status": "reading", "position": None})
    client.put(f"/api/papers/{paper_id}/reading", json={"status": "read", "position": None})
    recurring = _ids(client, "works")
    now = ctx.now_iso()
    ctx.store.knowledge.add_occurrence(
        ConceptOccurrence(recurring, peer, "core", None, 0, None, False, "h", "v", now)
    )
    for name in ("baseline", *(f"learnable term {index}" for index in range(6))):
        concept_id = ctx.store.knowledge.register(name, None, now).id
        ctx.store.knowledge.add_occurrence(
            ConceptOccurrence(
                concept_id,
                paper_id,
                "core",
                f"A verified definition of {name}.",
                0,
                None,
                True,
                "h",
                "v",
                now,
            )
        )
    page = client.get("/api/knowledge/pending").json()
    group = next(group for group in page["items"] if group["paper_id"] == paper_id)
    assert group["total"] == 8 and len(group["concepts"]) == 5
    assert group["concepts"][0]["concept_id"] == recurring
    states = {s["name"]: s for s in client.get(f"/api/papers/{paper_id}/concept-states").json()}
    assert states["baseline"]["status"] == "index"
    assert states["works"]["other_papers"] == [{"paper_id": peer, "title": "Other Reading Paper"}]
    assert client.get("/api/search", params={"q": "baseline"}).json()["hits"]
    baseline = states["baseline"]["concept_id"]
    client.post(f"/api/knowledge/concepts/{baseline}/stance", json={"stance": "track"})
    client.post(f"/api/knowledge/concepts/{_ids(client, 'problem')}/level", json={"level": 2})
    dismiss = "/api/knowledge/pending/dismiss-all"
    assert client.post(dismiss).json() == {"dismissed": 7}
    assert client.post(dismiss).json() == {"dismissed": 0}
    assert client.get("/api/knowledge/pending").json()["concepts"] == 0
    mine = client.get("/api/knowledge/mine").json()
    assert mine["counts"] == {"learning": 1, "mastered": 1, "pending": 0, "dismissed": 7}


def test_concept_note_revisions_projection_and_personal_search(kb):
    _, client, _ = kb
    concept_id = _ids(client, "problem")
    base = f"/api/knowledge/concepts/{concept_id}"
    client.post(f"{base}/stance", json={"stance": "track"})
    assert client.get(f"{base}/note").json() == {
        "concept_id": concept_id,
        "body": "",
        "revision": 0,
        "updated_at": None,
    }
    assert client.put(f"{base}/note", json={"body": "x" * 4001}).status_code == 422
    assert client.get("/api/knowledge/concepts/missing/note").status_code == 404
    assert client.put("/api/knowledge/concepts/missing/note", json={"body": "a"}).status_code == 404
    text = "My distinctive note about spectral geometry"
    saved = client.put(f"{base}/note", json={"body": text}).json()
    assert saved["revision"] == 1 and saved["updated_at"]
    assert client.get(f"{base}/note").json() == saved
    assert client.get(f"{base}/personal").json()["user_note"] == saved
    (row,) = client.get("/api/knowledge/mine", params={"q": "spectral geometry"}).json()["items"]
    assert row["concept"]["line"] == {
        "text": text,
        "authorship": "user",
        "paper_id": "",
        "page": None,
    }
    cleared = client.put(f"{base}/note", json={"body": ""}).json()
    assert cleared["body"] == "" and cleared["revision"] == 2
    assert client.get(f"{base}/personal").json()["user_note"] is None
    assert (
        client.get("/api/knowledge/mine", params={"q": "spectral geometry"}).json()["items"] == []
    )
    assert (
        client.get("/api/knowledge/mine").json()["items"][0]["concept"]["line"]["authorship"]
        == "author"
    )


@pytest.mark.parametrize("status", ["queued", "abandoned", "reading", "read"])
def test_seen_only_counts_reading_and_read_papers(kb, status):
    _, client, paper_id = kb
    concept_id = _ids(client, "problem")
    client.put(f"/api/papers/{paper_id}/reading", json={"status": status, "position": None})
    detail = client.get(f"/api/knowledge/concepts/{concept_id}/personal").json()
    assert detail["mastery"]["level"] == (1 if status in {"reading", "read"} else 0)


def test_page_annotation_qualifies_mentioned_concept_and_removal_revokes_signal(kb):
    _, client, paper_id = kb
    client.post(f"/api/papers/{paper_id}/open")
    assert client.get("/api/knowledge/pending").json()["concepts"] == 0
    result = client.post(
        f"/api/papers/{paper_id}/annotations",
        json={"kind": "highlight", "page": 0, "quote": "A remembered passage"},
    )
    assert result.status_code == 201
    concepts = client.get("/api/knowledge/pending").json()["items"][0]["concepts"]
    assert {concept["name"] for concept in concepts} == {"problem", "side note"}
    assert client.delete(f"/api/annotations/{result.json()['id']}").status_code == 204
    assert client.get("/api/knowledge/pending").json()["concepts"] == 0


def test_opening_queued_paper_starts_reading_without_losing_position(kb):
    _, client, paper_id = kb
    position = {"view": "pdf", "page": 1}
    client.put(f"/api/papers/{paper_id}/reading", json={"status": "queued", "position": position})
    opened = client.post(f"/api/papers/{paper_id}/open").json()
    assert opened["status"] == "reading" and opened["position"] == position
    assert client.get("/api/knowledge/pending").json()["concepts"] == 0
    assert client.post(f"/api/papers/{paper_id}/open").json() == opened


def test_track_without_answer_is_reviewed_next_day_and_not_repeated(kb):
    harness, client, paper_id = kb
    client.post(f"/api/papers/{paper_id}/open")
    _annotate_works(client, paper_id)
    concept_id = _ids(client, "problem")
    state = client.post(
        f"/api/knowledge/concepts/{concept_id}/stance", json={"stance": "track"}
    ).json()
    assert state["status"] == "learning" and state["mastery"]["level"] == 1
    summary = client.get("/api/knowledge/summary").json()
    assert (summary["due"], summary["learning"], summary["pending"]) == (0, 1, 1)
    assert summary["next_due_at"].startswith("2026-11-04")
    assert summary["tomorrow"] == 1
    harness.clock.advance(days=1)
    session = client.get("/api/knowledge/review").json()
    [item] = session["items"]
    assert item["prompt"]["form"] == "explain"
    assert item["prompt"]["reference"] == "author"
    assert item["prompt"]["definition"]["quote"] == "We study the problem."
    assert item["paper_titles"][paper_id] == "Personal One"
    rated = client.post(
        f"/api/knowledge/concepts/{concept_id}/review", json={"rating": "fuzzy"}
    ).json()
    assert rated["level"] == 1 and rated["reviews"] == 1
    assert client.get("/api/knowledge/review").json()["items"] == []
    mine = client.get("/api/knowledge/mine").json()
    assert [r["concept"]["concept_id"] for r in mine["items"]] == [concept_id]
    assert mine["items"][0]["concept"]["line"]["authorship"] == "author"


def test_dismiss_restore_and_dismiss_rest_of_paper(kb):
    _, client, paper_id = kb
    client.post(f"/api/papers/{paper_id}/open")
    _annotate_works(client, paper_id)
    concept_id = _ids(client, "problem")
    dismissed = client.post(
        f"/api/knowledge/concepts/{concept_id}/stance", json={"stance": "dismiss"}
    ).json()
    assert dismissed["status"] == "dismissed"
    assert client.get("/api/knowledge/pending").json()["concepts"] == 1
    detail = client.get(f"/api/knowledge/concepts/{concept_id}/personal").json()
    assert detail["status"] == "dismissed"
    restored = client.post(
        f"/api/knowledge/concepts/{concept_id}/stance", json={"stance": "track"}
    ).json()
    assert restored["status"] == "learning"
    result = client.post(f"/api/knowledge/papers/{paper_id}/dismiss-pending").json()
    assert result == {"dismissed": 1}
    assert client.get("/api/knowledge/pending").json()["items"] == []
    assert client.post("/api/knowledge/papers/nope/dismiss-pending").status_code == 404


def test_known_override_masters_and_shows_in_paper_states(kb):
    _, client, paper_id = kb
    client.put(f"/api/papers/{paper_id}/reading", json={"status": "read", "position": None})
    concept_id = _ids(client, "works")
    client.post(f"/api/knowledge/concepts/{concept_id}/level", json={"level": 2})
    states = {s["name"]: s for s in client.get(f"/api/papers/{paper_id}/concept-states").json()}
    assert [s["role"] for s in states.values()] == ["core", "prerequisite", "mentioned"]
    assert states["works"]["status"] == "mastered"
    assert states["problem"]["status"] == "pending"
    assert states["side note"]["status"] == "index"
    counts = client.get("/api/knowledge/mine").json()["counts"]
    assert (counts["mastered"], counts["learning"]) == (1, 0)


def test_counts_and_pages_come_from_server_and_match_database(kb):
    harness, client, paper_id = kb
    client.post(f"/api/papers/{paper_id}/open")
    store = harness.ctx.store
    now = harness.ctx.now_iso()
    for n in range(57):
        concept = store.knowledge.register(f"extra concept {n:02d}", None, now)
        store.knowledge.add_occurrence(
            ConceptOccurrence(concept.id, paper_id, "core", None, 0, None, False, "h", "v", now)
        )
        client.post(f"/api/knowledge/concepts/{concept.id}/stance", json={"stance": "track"})
    seen: list[str] = []
    offset = 0
    while True:
        page = client.get("/api/knowledge/mine", params={"limit": 20, "offset": offset}).json()
        seen += [row["concept"]["concept_id"] for row in page["items"]]
        offset += 20
        if offset >= page["total"]:
            break
    tracked = store.learning.concepts_with_events()
    assert page["total"] == page["concepts"] == page["counts"]["learning"] == 57
    assert len(seen) == len(set(seen)) == len(tracked) == 57
    engine = create_engine(load_config(harness.root / "config").database_url)
    with engine.connect() as connection:
        tracked_rows = connection.execute(
            text("SELECT count(DISTINCT concept_id) FROM mastery_event WHERE kind='track'")
        ).scalar_one()
    engine.dispose()
    assert tracked_rows == 57
    found = client.get("/api/knowledge/mine", params={"q": "concept 0", "limit": 5}).json()
    assert (found["concepts"], len(found["items"])) == (10, 5)


def test_daily_new_concept_limit_and_session_resume(kb):
    harness, client, _ = kb
    store = harness.ctx.store
    ids = []
    for n in range(7):
        concept = store.knowledge.register(f"limit concept {n}", None, harness.ctx.now_iso())
        ids.append(concept.id)
        client.post(f"/api/knowledge/concepts/{concept.id}/stance", json={"stance": "track"})
    harness.clock.advance(days=1)
    session = client.get("/api/knowledge/review").json()
    assert len(session["items"]) == 5 and session["due"] == 5
    for item in session["items"][:2]:
        client.post(
            f"/api/knowledge/concepts/{item['concept_id']}/review", json={"rating": "remembered"}
        )
    resumed = client.get("/api/knowledge/review").json()
    assert [i["concept_id"] for i in resumed["items"]] == [
        i["concept_id"] for i in session["items"][2:]
    ]
    harness.clock.advance(days=1)
    later = {i["concept_id"] for i in client.get("/api/knowledge/review").json()["items"]}
    assert set(ids) - {i["concept_id"] for i in session["items"]} <= later


def test_paper_grouping_and_old_cards_endpoint_is_gone(kb):
    _, client, paper_id = kb
    client.post(f"/api/papers/{paper_id}/open")
    concept_id = _ids(client, "problem")
    client.post(f"/api/knowledge/concepts/{concept_id}/stance", json={"stance": "track"})
    grouped = client.get("/api/knowledge/mine", params={"group": "paper"}).json()
    assert [(r["group"], r["group_title"]) for r in grouped["items"]] == [
        (paper_id, "Personal One")
    ]
    assert client.get("/api/knowledge/cards").status_code == 404
    assert client.get("/api/knowledge/mine", params={"group": "type"}).status_code == 422


def test_stance_requires_csrf(kb):
    _, client, _ = kb
    concept_id = _ids(client, "problem")
    token = client.headers.pop("X-CSRF-Token")
    response = client.post(f"/api/knowledge/concepts/{concept_id}/stance", json={"stance": "track"})
    client.headers["X-CSRF-Token"] = token
    assert response.status_code == 403


def test_personal_export_only_writes_personal_concepts(kb):
    _, client, paper_id = kb
    client.post(f"/api/papers/{paper_id}/open")
    concept_id = _ids(client, "problem")
    client.post(f"/api/knowledge/concepts/{concept_id}/stance", json={"stance": "track"})
    data = client.post("/api/exports/mine", json={"include_pdfs": False}).content
    archive = zipfile.ZipFile(io.BytesIO(data))
    concept_files = [name for name in archive.namelist() if name.startswith("concepts/")]
    assert len(concept_files) == 1
    text = archive.read(concept_files[0]).decode()
    assert text.startswith("# problem")
    assert "概念类型（模型标注，取各次出现中最多的）：方法" in text


def test_kind_grouping_shows_unclassified_last_and_pending_rows_carry_kind(kb):
    _, client, paper_id = kb
    client.put(f"/api/papers/{paper_id}/reading", json={"status": "read", "position": None})
    pending = client.get("/api/knowledge/pending").json()["items"][0]["concepts"]
    assert {c["kind"] for c in pending} == {"method"}
    for name in ("problem", "side note"):
        client.post(
            f"/api/knowledge/concepts/{_ids(client, name)}/stance", json={"stance": "track"}
        )
    page = client.get("/api/knowledge/mine", params={"group": "kind"}).json()
    rows = [(r["group"], r["concept"]["name"], r["concept"]["kind"]) for r in page["items"]]
    assert rows == [("method", "problem", "method"), ("", "side note", None)]
    assert page["total"] == page["concepts"] == 2
    states = {
        s["name"]: s["kind"] for s in client.get(f"/api/papers/{paper_id}/concept-states").json()
    }
    assert states == {"problem": "method", "works": "method", "side note": None}


def test_dismissed_concepts_can_be_filtered_and_restored(kb):
    _, client, paper_id = kb
    client.post(f"/api/papers/{paper_id}/open")
    concept_id = _ids(client, "problem")
    client.post(f"/api/knowledge/concepts/{concept_id}/stance", json={"stance": "dismiss"})
    assert client.get("/api/knowledge/mine").json()["items"] == []
    dismissed = client.get("/api/knowledge/mine", params={"status": "dismissed"}).json()
    assert [row["concept"]["concept_id"] for row in dismissed["items"]] == [concept_id]
    assert dismissed["counts"]["dismissed"] == 1
    client.post(f"/api/knowledge/concepts/{concept_id}/stance", json={"stance": "track"})
    restored = client.get("/api/knowledge/mine").json()
    assert [row["concept"]["concept_id"] for row in restored["items"]] == [concept_id]
