"""通过当前排队流程生成回答，保存缺少完整生产者的历史事实以核验 unknown。"""

from dataclasses import replace
from unittest.mock import patch

from litgleaner.application.documents import load_chunks, load_document
from litgleaner.application.pipeline import run_on_demand
from litgleaner.application.qa_context import build_inputs
from litgleaner.application.topics import active_topics
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.language import language_name
from tests.e2e.qa_thread_helpers import queue_on_paper


def legacy_question(harness, paper_id):
    ctx = harness.ctx
    question = queue_on_paper(ctx, paper_id, "Explain alpha evidence", request_id="first")
    state = ctx.store.papers.get_fulltext(paper_id)
    profile = "\n\n".join(topic.profile_text() for topic in active_topics(ctx).values())[:500]
    system = ctx.llm.require_route("ask").prompt.render(
        {"output_language": language_name(question.reading_language)}
    )
    _, inputs = build_inputs(
        question,
        load_document(ctx, state.doc_key),
        load_chunks(ctx, state.doc_key),
        profile,
        system,
    )
    add_answer = ctx.store.qa.add_answer

    def save_legacy(answer):
        return add_answer(
            replace(
                answer,
                input_hash=stable_hash(inputs),
                context={},
                request_producer_version=None,
            )
        )

    with patch.object(ctx.store.qa, "add_answer", side_effect=save_legacy):
        assert run_on_demand(ctx).ok
    return question
