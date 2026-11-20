from litgleaner.domain.identity import Alias
from tests.e2e.conftest import Harness, paper
from tests.e2e.test_rubric_settings_api import RUBRIC, TOPIC, VENUES, _authenticate, _body, _client


def _levels(h: Harness, relevance: int, novelty: int) -> None:
    values = {"relevance": relevance, "novelty": novelty, "evidence": 4, "reusability": 4}
    h.llm.overrides["assess"] = {
        "dimensions": {
            k: {"level": level, "reason": "已有分项", "quote": None} for k, level in values.items()
        },
        "goal_links": [
            {"goal_id": "g1", "reuse": "问题定义", "quote": "We study the problem.", "page": 0},
            {"goal_id": "g1", "reuse": "页码有误", "quote": "We study the problem.", "page": 1},
        ],
    }


def test_ranking_preview_compares_same_papers_without_writes_or_model_calls(harness):
    h = harness
    _levels(h, 5, 1)
    h.write_papers([paper("Relevance")])
    assert h.run().ok
    _levels(h, 2, 5)
    h.clock.advance(days=1)
    h.write_papers([paper("Relevance"), paper("Novelty")])
    assert h.run().ok
    before = h.llm_calls()

    with _client(h, writable=False) as client:
        _authenticate(client)
        baseline = client.get(RUBRIC).json()
        body = _body(client)
        body["dimensions"][0]["weight"] = 15
        body["dimensions"][1]["weight"] = 45
        result = client.post(f"{RUBRIC}/preview", json=body)
        assert result.status_code == 200, result.text
        preview = result.json()
        assert preview["comparable"] == 2 and preview["missing"] == 0
        assert [
            (row["title"], row["before_rank"], row["after_rank"]) for row in preview["rows"]
        ] == [("Novelty", 2, 1), ("Relevance", 1, 2)]
        assert len(preview["rows"][0]["changed_levels"]) == 2
        assert preview["changed_total"] == 2
        assert sum(item["after"] for item in preview["tier_counts"]) == 2
        body["dimensions"][0]["question"] += " 有哪些证据？"
        assert client.post(f"{RUBRIC}/preview", json=body).json() == {
            "state": "reassessment_required",
            "comparable": 0,
            "missing": 2,
            "rows": [],
            "changed_total": 0,
            "tier_counts": [],
        }
        assert client.get(RUBRIC).json() == baseline
        coverage = client.get(f"/api/topics/{TOPIC}/survey/goals")
        assert coverage.status_code == 200 and coverage.json()["g1"] == 2
    assert h.llm_calls() == before
    assert not h.ctx.store.jobs.due("assess", h.ctx.now_iso())
    assert not (h.root / "config" / "rubrics" / f"{TOPIC}.json").exists()


def test_publication_import_groups_issn_and_preserves_metrics_across_imports(harness):
    harness.write_papers(
        [
            paper("Known venue", 4, venue="Example Journal", issn="2041-1723"),
            paper("Legacy venue name", 4, venue="Example Journal"),
            paper("Namesake", 4, venue="Renamed Journal", issn="0162-8828"),
        ]
    )
    assert harness.run().ok
    with _client(harness) as client:
        _authenticate(client)
        header = "name,issn,publisher,indexes,system,year,subject,source,tier,impact_factor\n"
        for row in (
            "Example Journal,2041-1723,Publisher,SCIE,JCR,2024,Robotics,Institution,Q2,3.1",
            "Renamed Journal,2041-1723,,,JCR,2025,Robotics,Institution,Q1,4.2",
            "Renamed Journal,2041-1723,,,CAS,2025,Engineering,Archive,2区,",
        ):
            response = client.post(
                f"{VENUES}/import", json={"csv_text": header + row, "mode": "merge"}
            )
            assert response.status_code == 200, response.text
        catalog = client.get(VENUES).json()
        (entry,) = catalog["entries"]
        shown = {**entry, "open": None}
        assert entry["publisher"] == "Publisher" and entry["indexes"] == ["SCIE"]
        assert [(m["year"], m["system"], m["tier"], m["source"]) for m in entry["metrics"]] == [
            (2025, "CAS", "2区", "Archive"),
            (2025, "JCR", "Q1", "Institution"),
            (2024, "JCR", "Q2", "Institution"),
        ]
        for slug, expected in (
            ("known-venue", shown),
            ("legacy-venue-name", shown),
            ("namesake", None),
        ):
            (key,) = harness.ctx.store.papers.find_ids_by_aliases(
                (Alias("doi", f"10.1000/{slug}"),)
            )
            response = client.get(f"/api/papers/{key}")
            assert response.status_code == 200 and response.json()["publication"] == expected
            harness.ctx.store.reader.set_state(key, "queued", None, harness.ctx.now_iso())
        library = client.get("/api/library").json()
        assert {item["title"]: item["publication"] for item in library["items"]} == {
            "Known venue": shown,
            "Legacy venue name": shown,
            "Namesake": None,
        }
