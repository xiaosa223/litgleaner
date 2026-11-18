import pytest
from alembic import command
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from litgleaner.infra.db.database import Database
from litgleaner.infra.db.migrate import alembic_config


def test_structured_fulltext_migration_round_trip_preserves_pdf_and_constraints(tmp_path):
    url = f"sqlite:///{tmp_path / 'structured.db'}"
    config = alembic_config(url)
    command.upgrade(config, "0032")
    db = Database(url)
    try:
        db.write(
            text(
                "INSERT INTO paper(id,title,title_key,authors,first_seen_at) "
                "VALUES ('P','P','p','[]','t')"
            )
        )
        db.write(
            text(
                "INSERT INTO fulltext(paper_id,status,pdf_sha256,updated_at) "
                "VALUES ('P','available','pdf','t')"
            )
        )
        legacy = db.fetch(text("SELECT * FROM fulltext"))[0]
        command.upgrade(config, "0033")
        assert db.fetch(
            text("SELECT source_sha256,source_format,source_provider FROM fulltext")
        ) == [(None, None, None)]
        with pytest.raises(IntegrityError, match="ck_fulltext_source_format"):
            db.write(text("UPDATE fulltext SET source_format='pdf'"))
        db.write(
            text(
                "UPDATE fulltext SET source_sha256='markup',source_format='html',"
                "source_provider='origin'"
            )
        )
        command.downgrade(config, "0032")
        assert db.fetch(text("SELECT * FROM fulltext")) == [legacy]
        assert db.fetch(text("PRAGMA foreign_key_check")) == []
        assert db.fetch(text("PRAGMA integrity_check"))[0][0] == "ok"
    finally:
        db.dispose()
