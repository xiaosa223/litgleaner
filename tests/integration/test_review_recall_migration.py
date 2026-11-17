import json

import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from litgleaner.infra.db.database import Database
from litgleaner.infra.db.migrate import alembic_config, upgrade_database


@pytest.fixture
def legacy(tmp_path):
    url = f"sqlite:///{tmp_path / 'learning.db'}"
    command.upgrade(alembic_config(url), "0031")
    db = Database(url)
    statements = (
        "INSERT INTO paper(id,title,title_key,authors,first_seen_at) VALUES ('P','P','p','[]','t')",
        "INSERT INTO concept(id,name,created_at) VALUES ('C','Concept','t')",
        "INSERT INTO explanation(id,paper_id,kind,fingerprint,producer_version,reading_language,"
        "created_at,data) VALUES ('G','P','guide','f','v','zh','t','{}')",
        "INSERT INTO answer_card(id,paper_id,explanation_id,question_index,revision,text,"
        "created_at) "
        "VALUES ('A','P','G',0,1,'Original user answer','t')",
        "INSERT INTO answer_evaluation(id,card_id,model,prompt_version,input_hash,created_at,data) "
        "VALUES ('E','A','m','v','h','t','{}')",
    )
    for statement in statements:
        db.write(text(statement))
    yield url, db
    db.dispose()


def test_recall_migration_preserves_answers_evaluations_foreign_keys_and_immutability(legacy):
    url, db = legacy
    before = db.fetch(text("SELECT id,paper_id,explanation_id,text FROM answer_card"))
    upgrade_database(url)
    assert db.fetch(text("SELECT id,paper_id,explanation_id,text FROM answer_card")) == before
    assert db.fetch(text("SELECT card_id FROM answer_evaluation"))[0].card_id == "A"
    assert db.fetch(text("PRAGMA foreign_key_check")) == []
    assert db.fetch(text("PRAGMA integrity_check"))[0][0] == "ok"
    for statement in ("UPDATE answer_card SET text='Changed'", "DELETE FROM answer_card"):
        with pytest.raises(IntegrityError, match="immutable"):
            db.write(text(statement))
    command.downgrade(alembic_config(url), "0031")
    assert db.fetch(text("SELECT id,paper_id,explanation_id,text FROM answer_card")) == before
    assert db.fetch(text("PRAGMA foreign_key_check")) == []
    with pytest.raises(IntegrityError, match="immutable"):
        db.write(text("DELETE FROM answer_card"))


def test_recall_origin_constraints_and_lossless_downgrade_guard(legacy):
    url, db = legacy
    upgrade_database(url)
    values = {
        "question": json.dumps({"index": 0, "kind": "understand", "text": "Explain concept"}),
    }
    sql = (
        "INSERT INTO answer_card(id,paper_id,explanation_id,question_index,revision,text,"
        "created_at,concept_id,review_key,review_question) "
        "VALUES ('R','P',:guide,0,1,'My recall','t','C','review',:question)"
    )
    with pytest.raises(IntegrityError, match="ck_answer_card_origin"):
        db.write(text(sql).bindparams(guide="G", **values))
    db.write(text(sql).bindparams(guide=None, **values))
    with pytest.raises(RuntimeError, match="复习回忆"):
        command.downgrade(alembic_config(url), "0031")
    assert db.fetch(text("SELECT text FROM answer_card WHERE id='R'"))[0].text == "My recall"
    assert db.fetch(text("SELECT version_num FROM alembic_version"))[0][0] == "0032"
