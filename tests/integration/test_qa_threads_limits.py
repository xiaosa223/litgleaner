from sqlalchemy import text
from tests.integration.test_qa_threads_storage import question, store, thread

from litgleaner.domain.qa import Answer, Statement

__all__ = ["store"]


def test_thread_list_limits_recent_threads_and_selects_latest_question(store):
    items = [thread(updated_at=f"t{index:04d}") for index in range(205)]
    for item in items:
        store.qa.add_thread(item)
    latest = items[-1]
    first = question(latest, created_at="t0204", text="First")
    second = question(latest, created_at="t0204", id="zzzz", request_id="second", text="Latest")
    store.qa.add_question(first)
    store.qa.add_question(second)
    store.qa.add_answer(
        Answer(
            "answer",
            "P",
            second.id,
            (Statement("Answer", (), True),),
            "model",
            "producer",
            "hash",
            "t0205",
        )
    )
    result = store.qa.threads("paper", "P")
    assert len(result) == 200
    assert [item.id for item in result] == [item.id for item in reversed(items[5:])]
    assert result[0].last_question == "Latest"


def test_thread_list_has_no_correlated_latest_question_lookup(store, monkeypatch):
    statements = []
    original = store._db.fetch

    def capture(statement):
        statements.append(statement)
        return original(statement)

    monkeypatch.setattr(store._db, "fetch", capture)
    store.qa.threads("paper", "P")
    assert len(statements) == 1
    sql = str(statements[0].compile(compile_kwargs={"literal_binds": True}))
    plan = original(text(f"EXPLAIN QUERY PLAN {sql}"))
    assert not any("CORRELATED SCALAR SUBQUERY" in row.detail for row in plan)
