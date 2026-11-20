import json
from dataclasses import asdict

import pytest
from alembic import command
from ulid import ULID

from litgleaner.application import qa
from litgleaner.application.pipeline import run_on_demand
from litgleaner.application.qa_memory_input import prepare
from litgleaner.application.qa_memory_state import check
from litgleaner.application.stale_inputs import StaleInputs
from litgleaner.application.stale_language import check_answers
from litgleaner.domain.evidence import clean_untrusted
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.qa import Answer, Citation, Statement
from litgleaner.infra.config import load_config
from litgleaner.infra.db.migrate import alembic_config, upgrade_database
from tests.e2e.qa_thread_helpers import queue_on_paper
from tests.e2e.relate_helpers import HERE
from tests.e2e.test_qa_memory_workflow import memory_case

__all__ = ["memory_case"]


def _legacy_version(question):
    data = asdict(question)
    data.pop("thread_id")
    return stable_hash(data)


def _legacy_prepare(ctx, question, images=()):
    manifest = prepare(ctx, question, images=images)
    manifest["question_hash"] = _legacy_version(question)
    for source in manifest["sources"]:
        if source["kind"] == "question":
            source["version"] = _legacy_version(ctx.store.qa.question(source["source_id"]))
    data = json.loads(manifest["inputs"])
    data["sources"] = manifest["sources"]
    manifest["inputs"] = clean_untrusted(json.dumps(data, ensure_ascii=False, sort_keys=True))
    return manifest


@pytest.mark.parametrize("saved", [False, True])
def test_upgrade_keeps_legacy_frozen_answers_questions_and_pending_jobs_current(
    harness, memory_case, monkeypatch, saved
):
    main, other, _, _ = memory_case
    historical = queue_on_paper(
        harness.ctx, other, "Compare attention alignment experiments", request_id="history"
    )
    harness.ctx.store.qa.add_answer(
        Answer(
            str(ULID()),
            other,
            historical.id,
            (Statement("Earlier answer", (), True),),
            "strong",
            "prompt",
            "input",
            harness.ctx.now_iso(),
        )
    )
    monkeypatch.setattr(qa, "prepare", _legacy_prepare)
    question = queue_on_paper(
        harness.ctx, main, "Compare attention alignment experiments", request_id="legacy"
    )
    manifest = harness.ctx.store.jobs.get(qa.question_job_key(question.id)).payload["context"]
    assert any(s["source_id"] == historical.id for s in manifest["sources"])
    answer_id = str(ULID())
    if saved:
        harness.ctx.store.qa.add_answer(
            Answer(
                answer_id,
                main,
                question.id,
                (Statement("Grounded answer", (Citation(main, 2, HERE),), False),),
                "strong",
                manifest["prompt"],
                stable_hash(manifest["inputs"]),
                harness.ctx.now_iso(),
                manifest,
                manifest["producer"],
            )
        )
    url = load_config(harness.root / "config").database_url
    command.downgrade(alembic_config(url), "0026")
    upgrade_database(url)
    loaded = harness.ctx.store.qa.question(question.id)
    basis = StaleInputs(harness.ctx, harness.ctx.store.stale_snapshot())
    assert check(basis, loaded, manifest) == ((), ())
    if saved:
        state = next(row for row in check_answers(basis) if row.id == answer_id)
        assert state.status == "current"
    else:
        assert run_on_demand(harness.ctx).ok
        assert qa.answer(harness.ctx, loaded.id) is not None
