import pytest
from alembic import command
from sqlalchemy import text
from ulid import ULID

from litgleaner.infra.db.database import Database
from litgleaner.infra.db.migrate import alembic_config, current_revision, upgrade_database


@pytest.fixture
def legacy(tmp_path):
    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    command.upgrade(alembic_config(url), "0026")
    db = Database(url)
    for paper_id in ("P1", "P2"):
        db.write(
            text(
                "INSERT INTO paper(id,title,title_key,authors,first_seen_at) "
                "VALUES (:id,:id,:id,'[]','t')"
            ).bindparams(id=paper_id)
        )
        db.write(
            text(
                "INSERT INTO qa_message VALUES (:id,:paper,'question',NULL,:id,:id,NULL,'{}','t1')"
            ).bindparams(id="Q" + paper_id, paper=paper_id)
        )
        db.write(
            text(
                "INSERT INTO qa_message VALUES "
                "(:id,:paper,'answer',:parent,NULL,:id,NULL,'{}','t2')"
            ).bindparams(id="A" + paper_id, paper=paper_id, parent="Q" + paper_id)
        )
    yield url, db
    db.dispose()


def test_backfill_keeps_immutable_messages_fts_and_reversible_paper_data(legacy):
    url, db = legacy
    old = db.fetch(text("SELECT * FROM qa_message ORDER BY id"))
    search = db.fetch(text("SELECT rowid,* FROM memory_fts ORDER BY rowid"))
    upgrade_database(url)
    threads = db.fetch(text("SELECT * FROM qa_thread ORDER BY paper_id"))
    assert len(threads) == 2
    assert all(str(ULID.from_str(row.id)) == row.id for row in threads)
    assert all(row.scope == "paper" and row.title == "Q" + row.paper_id for row in threads)
    for row in threads:
        messages = db.fetch(
            text("SELECT * FROM qa_message WHERE thread_id=:id").bindparams(id=row.id)
        )
        assert {message.paper_id for message in messages} == {row.paper_id}
        assert len(messages) == 2
    assert db.fetch(text("SELECT rowid,* FROM memory_fts ORDER BY rowid")) == search
    command.downgrade(alembic_config(url), "0026")
    assert db.fetch(text("SELECT * FROM qa_message ORDER BY id")) == old
    assert db.fetch(text("SELECT rowid,* FROM memory_fts ORDER BY rowid")) == search
    upgrade_database(url)
    assert len(db.fetch(text("SELECT * FROM qa_thread"))) == 2


def test_library_messages_refuse_lossy_downgrade(legacy):
    url, db = legacy
    upgrade_database(url)
    db.write(text("INSERT INTO qa_thread VALUES ('L','library',NULL,'','t','t',NULL)"))
    db.write(
        text(
            "INSERT INTO qa_message(id,paper_id,role,request_id,text,data,created_at,thread_id) "
            "VALUES ('LQ',NULL,'question','r','library question','{}','t','L')"
        )
    )
    with pytest.raises(ValueError, match="全库问答"):
        command.downgrade(alembic_config(url), "0026")
    assert current_revision(url) == "0027"
    assert db.fetch(text("SELECT id FROM qa_message WHERE id='LQ'"))


def test_downgrade_rejects_cross_thread_request_collisions_without_data_loss(legacy):
    url, db = legacy
    upgrade_database(url)
    db.write(text("INSERT INTO qa_thread VALUES ('P1-other','paper','P1','','t','t',NULL)"))
    db.write(
        text(
            "INSERT INTO qa_message(id,paper_id,role,request_id,text,data,created_at,thread_id) "
            "VALUES ('collision','P1','question','QP1','question','{}','t','P1-other')"
        )
    )
    with pytest.raises(ValueError, match="request_id"):
        command.downgrade(alembic_config(url), "0026")
    assert current_revision(url) == "0027"
    assert db.fetch(text("SELECT id FROM qa_message WHERE id='collision'"))
