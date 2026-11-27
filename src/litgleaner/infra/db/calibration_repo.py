"""Topic-scoped evidence for offline rubric calibration."""

import json
from datetime import datetime

from sqlalchemy import select, text

from litgleaner.application.rubric_calibration import CalibrationSample, evaluate
from litgleaner.application.stages.score import ScoringInputs
from litgleaner.domain.errors import ConfigError
from litgleaner.domain.identity import normalize_doi
from litgleaner.domain.topic import Topic
from litgleaner.infra.db.citation_repo import SqlCitationRepo
from litgleaner.infra.db.database import Database, requested_ids
from litgleaner.infra.db.judgments_repo import SqlJudgmentRepo
from litgleaner.infra.db.papers_repo import SqlPaperRepo
from litgleaner.infra.db.schema import paper_alias, triage
from litgleaner.infra.read_settings import ReadSettings

_FEEDBACK = text("""
    WITH evidence AS (
        SELECT f.paper_id, f.created_at, f.id,
               CASE WHEN f.action = 'save_to_library' THEN 'save' ELSE f.action END AS action
        FROM feedback f LEFT JOIN digest d ON d.id = f.digest_id
        WHERE f.action IN ('read', 'save', 'save_to_library', 'dismiss')
          AND ((f.digest_id IS NULL AND json_extract(f.payload, '$.topic_id') IS NULL)
               OR coalesce(d.topic_id, json_extract(f.payload, '$.topic_id')) = :topic)
        UNION ALL
        SELECT paper_id, updated_at, '', 'read' FROM reading_state WHERE status = 'read'
        UNION ALL
        SELECT paper_id, saved_at, '', 'save' FROM library_entry
    ), latest AS (
        SELECT paper_id, action, row_number() OVER (
            PARTITION BY paper_id ORDER BY julianday(created_at) DESC, id DESC, action
        ) AS position
        FROM evidence
        WHERE paper_id IN (SELECT value FROM json_each(:cohort))
    )
    SELECT paper_id, action FROM latest WHERE position = 1
""")


def _seeds(db: Database, topic: Topic) -> dict[str, str | None]:
    seeds: dict[str, str | None] = {
        doi: None
        for value in (*topic.seeds.dois, *topic.seeds.anchor_dois)
        if (doi := normalize_doi(value)) is not None
    }
    rows = db.fetch(
        select(paper_alias.c.value, paper_alias.c.paper_id).where(
            paper_alias.c.scheme == "doi", paper_alias.c.value.in_(requested_ids(seeds))
        )
    )
    seeds.update((row.value, row.paper_id) for row in rows)
    return seeds


def _sample(
    db: Database, judgments: SqlJudgmentRepo, topic: Topic, semantic_hash: str
) -> CalibrationSample:
    assessments = judgments.latest_assessments(topic.id, topic.topic_hash, semantic_hash)
    triage_rows = db.fetch(
        select(triage.c.paper_id, triage.c.relevant).where(
            triage.c.topic_id == topic.id, triage.c.topic_hash == topic.topic_hash
        )
    )
    outcomes = {row.paper_id: row.relevant for row in triage_rows}
    seeds = _seeds(db, topic)
    cohort = (
        set(outcomes)
        | {item.paper_id for item in assessments}
        | {paper_id for paper_id in seeds.values() if paper_id is not None}
    )
    rows = db.fetch(_FEEDBACK.bindparams(topic=topic.id, cohort=json.dumps(sorted(cohort))))
    return CalibrationSample(
        assessments, outcomes, {row.paper_id: row.action for row in rows}, seeds
    )


def calibrate(config: ReadSettings, topic_id: str) -> dict[str, object]:
    topic = config.topics.get(topic_id)
    if topic is None:
        raise ConfigError(f"未找到主题：{topic_id}")
    rubric = config.rubrics[topic.rubric]
    db = Database(config.database_url, read_only=True)
    judgments = SqlJudgmentRepo(db)
    inputs = ScoringInputs(
        SqlPaperRepo(db),
        judgments,
        SqlCitationRepo(db),
        config.venue_catalog,
        config.timezone,
        lambda: datetime.now(config.timezone).date(),
        lambda alias: alias.scheme in {"preprint", "arxiv", "biorxiv", "medrxiv"},
    )
    try:
        with db.read_snapshot():
            return evaluate(
                topic.id, rubric, _sample(db, judgments, topic, rubric.semantic_hash), inputs
            )
    finally:
        db.dispose()
