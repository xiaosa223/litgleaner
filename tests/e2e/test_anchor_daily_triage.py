"""日常被引取回的引用事实在模型初筛前可用。"""

from litgleaner.application.citations import cites_anchor
from litgleaner.application.stages.triage import TriageStage
from litgleaner.application.topics import sync_topics
from litgleaner.domain.query import CitationWatch
from litgleaner.ports.source import FetchResult
from tests.e2e.test_daily_citation_ingest import edge, found_id, record, run


def test_discovered_citation_is_saved_before_anchored_triage(harness):
    harness.edit_yaml(
        "topics/alpha-topic.yaml",
        lambda data: data.update(
            query={"include": ["alpha"], "anchors": ["alpha"]},
            seeds={"anchor_dois": ["10.1000/dataset"]},
        ),
    )
    harness.rebuild()
    sync_topics(harness.ctx)
    candidate = record("unrelated", abstract="A study without the named object")
    run(
        harness,
        FetchResult((candidate,), "complete", citations=(edge(candidate, "dataset"),)),
        query=CitationWatch(dois=("10.1000/dataset",)),
    )
    paper_id = found_id(harness, candidate)
    assert cites_anchor(harness.ctx, paper_id, harness.ctx.topics["alpha-topic"])
    specs = tuple(TriageStage().plan(harness.ctx))
    assert len(specs) == 1
    TriageStage().process(harness.ctx, specs[0].payload)
    assert harness.llm_calls("triage") == 1
