import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from litgleaner.domain.concept_keys import rule_candidate_id
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.migrate import alembic_config, upgrade_database

_CONCEPTS = (
    ("C1", "linear probe", "2026-11-01"),
    ("C2", "linear-probes", "2026-11-02"),
    ("C3", "SHAP", "2026-11-01"),
    ("C4", "SHapley Additive exPlanations (SHAP)", "2026-11-03"),
    ("C5", "Transformer", "2026-11-01"),
    ("C6", "EEG", "2026-11-01"),
    ("C7", "electroencephalogram (EEG)", "2026-11-04"),
)


@pytest.fixture
def legacy(tmp_path):
    url = f"sqlite:///{tmp_path / 'legacy.db'}"
    command.upgrade(alembic_config(url), "0028")
    db = Database(url)
    db.write(
        text(
            "INSERT INTO paper(id,title,title_key,authors,first_seen_at) "
            "VALUES ('P','P','p','[]','t')"
        )
    )
    for cid, name, at in _CONCEPTS:
        db.write(
            text("INSERT INTO concept(id,name,created_at) VALUES (:id,:name,:at)").bindparams(
                id=cid, name=name, at=at
            )
        )
    db.write(
        text(
            "INSERT INTO explanation(id,paper_id,kind,fingerprint,producer_version,"
            "reading_language,created_at,data) VALUES ('G','P','guide','f','v','zh','t','{}')"
        )
    )
    db.write(text("INSERT INTO concept_merge_candidate VALUES ('M1','C7','C6','模型提议','G','t')"))
    yield url, db
    db.dispose()


def _merges(db: Database) -> list:
    return db.fetch(text("SELECT * FROM concept_merge_candidate ORDER BY id"))


def test_upgrade_backfills_rule_candidates_once_and_keeps_model_rows(legacy):
    url, db = legacy
    upgrade_database(url)
    rows = {row.id: row for row in _merges(db)}
    assert rows["M1"].source == "model" and rows["M1"].guide_id == "G"
    rule = {(r.concept_a, r.concept_b) for r in rows.values() if r.source == "rule"}
    assert rule == {("C2", "C1"), ("C3", "C4")}
    assert rule_candidate_id("C1", "C2") in rows
    assert all(r.guide_id is None for r in rows.values() if r.source == "rule")
    assert rows[rule_candidate_id("C1", "C2")].created_at == "2026-11-02"
    with pytest.raises(IntegrityError):
        db.write(
            text(
                "INSERT INTO concept_merge_candidate(id,concept_a,concept_b,reason,guide_id,"
                "created_at,source) VALUES ('X','C5','C1','r',NULL,'t','model')"
            )
        )
    with pytest.raises(IntegrityError, match="immutable"):
        db.write(text("DELETE FROM concept_merge_candidate WHERE id='M1'"))
    assert db.fetch(text("PRAGMA integrity_check"))[0][0] == "ok"


def test_downgrade_removes_rule_rows_and_refuses_when_user_decided(legacy):
    url, db = legacy
    before = db.fetch(text("SELECT sql FROM sqlite_master WHERE name='concept_merge_candidate'"))
    upgrade_database(url)
    command.downgrade(alembic_config(url), "0028")
    assert (
        db.fetch(text("SELECT sql FROM sqlite_master WHERE name='concept_merge_candidate'"))
        == before
    )
    assert [row.id for row in _merges(db)] == ["M1"]
    upgrade_database(url)
    target = rule_candidate_id("C1", "C2")
    db.write(
        text("INSERT INTO concept_decision VALUES ('D1',:t,'rejected','t')").bindparams(t=target)
    )
    with pytest.raises(RuntimeError, match="规则"):
        command.downgrade(alembic_config(url), "0028")
    assert len(_merges(db)) == 3
