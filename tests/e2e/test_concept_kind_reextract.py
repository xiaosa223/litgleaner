from litgleaner.application import reextract
from tests.e2e.reextract_helpers import consume, queued, ready, respond


def test_old_extraction_is_listed_and_explicit_reextract_records_kind(harness, monkeypatch):
    paper_id = ready(harness)
    assert {row.state for row in reextract.preview(harness.ctx).items} == {"ready"}
    assert harness.llm_calls() == 0
    respond(harness, monkeypatch)
    queued(harness)
    assert consume(harness).done == 1
    saved = harness.ctx.store.papers.get_extraction(paper_id)
    assert saved.data["key_concepts"][0]["kind"] == "method"
    concept = harness.ctx.store.knowledge.resolve("Transformer")
    [occurrence] = harness.ctx.store.knowledge.occurrences(concept.id)
    assert occurrence.kind == "method"
