from dataclasses import replace

import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from ulid import ULID

from litgleaner.domain.paper import Paper
from litgleaner.domain.qa import Answer, QAThread, Question, Statement
from litgleaner.infra.db.migrate import upgrade_database
from litgleaner.infra.db.store import SqlStore


@pytest.fixture
def store(tmp_path):
    url = f"sqlite:///{tmp_path / 'threads.db'}"
    upgrade_database(url)
    result = SqlStore(url)
    result.papers.insert(Paper("P", "Paper", "paper", None, (), None, None, None, "t"))
    yield result
    result.dispose()


def thread(scope="paper", paper_id="P", **changes):
    return replace(QAThread(str(ULID()), scope, paper_id, "", "t1", "t1"), **changes)


def question(item, **changes):
    return replace(
        Question(
            str(ULID()),
            item.paper_id,
            "request",
            "First question",
            None,
            None,
            "zh-CN",
            "t2",
            item.id,
        ),
        **changes,
    )


def test_thread_scope_constraints(store):
    for item in (thread(paper_id=None), thread("library", "P"), thread("invalid")):
        with pytest.raises(IntegrityError, match="CHECK"):
            store.qa.add_thread(item)
    assert store.qa.add_thread(thread("library", None))


def test_thread_messages_request_identity_and_title(store):
    first, second = thread(), thread()
    store.qa.add_thread(first)
    store.qa.add_thread(second)
    q1, q2 = question(first), question(second)
    assert store.qa.add_question(q1) and store.qa.add_question(q2)
    assert not store.qa.add_question(replace(q1, id=str(ULID())))
    assert store.qa.by_request(first.id, "request") == q1
    assert store.qa.thread_questions(first.id) == (q1,)
    assert store.qa.thread_questions(second.id) == (q2,)
    assert store.qa.thread(first.id).title == "First question"
    assert store.qa.rename_thread(first.id, "Custom", "t3")
    assert store.qa.thread(first.id).title == "Custom"
    assert store.qa.threads("paper", "P")[0].id == first.id
    assert store.qa.threads("paper", "P")[0].last_question == "First question"


def test_library_questions_have_no_paper_and_thread_immutability(store):
    item = thread("library", None)
    store.qa.add_thread(item)
    q = question(item)
    assert store.qa.add_question(q)
    assert store.qa.question(q.id) == q
    with pytest.raises(IntegrityError, match="qa_message_immutable"):
        store._db.write(
            text("UPDATE qa_message SET thread_id='bad' WHERE id=:id").bindparams(id=q.id)
        )
    with pytest.raises(IntegrityError, match="qa_thread_invalid"):
        store.qa.add_question(replace(q, id=str(ULID()), paper_id="P", request_id="bad"))


def test_answer_updates_thread_activity_and_completed_history_skips_pending(store):
    item = thread()
    store.qa.add_thread(item)
    first = question(item)
    store.qa.add_question(first)
    reply = Answer(
        str(ULID()),
        "P",
        first.id,
        (Statement("Answer", (), True),),
        "model",
        "producer",
        "hash",
        "t3",
    )
    store.qa.add_answer(reply)
    assert store.qa.thread(item.id).updated_at == "t3"
    for index in range(110):
        store.qa.add_question(
            question(item, id=str(ULID()), request_id=f"r-{index}", created_at="t4")
        )
    assert store.qa.completed_questions(item.id, ("t9", "z"), "zh-CN") == (first,)
    assert store.qa.completed_questions(item.id, ("t9", "z"), "en") == ()
