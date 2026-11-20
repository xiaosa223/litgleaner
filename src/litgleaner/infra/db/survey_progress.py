"""单次批量查询本轮论文的进度事实。"""

import json
from typing import Any

from sqlalchemy import Row, text

from litgleaner.domain.identity import Alias
from litgleaner.domain.timestamps import timestamp
from litgleaner.infra.db.database import Database
from litgleaner.ports.survey_progress import PaperFact

_FACTS = """
WITH candidates AS (SELECT value AS id FROM json_each(:paper_ids)),
latest_assessment AS (
    SELECT a.*,row_number() OVER (PARTITION BY a.paper_id ORDER BY a.id DESC) AS n
    FROM assessment a JOIN candidates c ON c.id=a.paper_id
    WHERE a.topic_id=:topic_id AND a.topic_hash=:topic_hash
      AND (:semantic_hash='' OR a.semantic_hash=:semantic_hash)
), latest_score AS (
    SELECT s.*,row_number() OVER (
        PARTITION BY s.assessment_id ORDER BY s.created_at DESC,s.policy_hash DESC
    ) AS n FROM score s JOIN latest_assessment a ON a.id=s.assessment_id AND a.n=1
    WHERE :policy_hash='' OR s.policy_hash=:policy_hash
), latest_extraction AS (
    SELECT e.paper_id,e.created_at,row_number() OVER (
        PARTITION BY e.paper_id ORDER BY julianday(e.created_at) DESC,e.id DESC
    ) AS n FROM extraction e JOIN candidates c ON c.id=e.paper_id
)
SELECT p.id AS paper_id,p.title,p.abstract,p.venue,p.issn,p.publication_types,
    (SELECT json_group_array(json_array(pa.scheme,pa.value)) FROM paper_alias pa
        WHERE pa.paper_id=p.id) AS aliases,t.relevant,t.reason,
    f.status AS fulltext_status,f.pdf_sha256,
    coalesce(f.provider,art.producer) AS provider,s.score,a.id AS assessment_id,
    e.paper_id IS NOT NULL AS extraction_exists,
    json_array(p.first_seen_at,t.created_at,f.updated_at,
        a.created_at,s.created_at,e.created_at) AS change_times,
    EXISTS (
        SELECT 1 FROM citation cit WHERE cit.citing_paper_id=p.id AND (
            EXISTS (SELECT 1 FROM json_each(cit.cited_aliases) alias
                JOIN json_each(:anchor_dois) anchor
                ON json_extract(alias.value,'$.scheme')='doi'
                AND json_extract(alias.value,'$.value')=anchor.value)
            OR EXISTS (SELECT 1 FROM paper_alias pa JOIN json_each(:anchor_dois) anchor
                ON pa.scheme='doi' AND pa.value=anchor.value
                WHERE pa.paper_id=cit.cited_paper_id)
        )
    ) AS cites_anchor
FROM candidates c JOIN paper p ON p.id=c.id
LEFT JOIN triage t ON t.paper_id=p.id AND t.topic_id=:topic_id AND t.topic_hash=:topic_hash
LEFT JOIN fulltext f ON f.paper_id=p.id
LEFT JOIN artifact art ON art.sha256=f.pdf_sha256 AND art.kind='pdf'
LEFT JOIN latest_assessment a ON a.paper_id=p.id AND a.n=1
LEFT JOIN latest_score s ON s.assessment_id=a.id AND s.n=1
LEFT JOIN latest_extraction e ON e.paper_id=p.id AND e.n=1
ORDER BY p.id
"""


def _fact(row: Row[Any]) -> PaperFact:
    return PaperFact(
        paper_id=row.paper_id,
        title=row.title,
        abstract=row.abstract,
        changed_at=max((value for value in json.loads(row.change_times) if value), key=timestamp),
        relevant=None if row.relevant is None else bool(row.relevant),
        reason=row.reason,
        fulltext_status=row.fulltext_status,
        pdf_sha256=row.pdf_sha256,
        provider=row.provider,
        score=None if row.score is None else float(row.score),
        cites_anchor=bool(row.cites_anchor),
        assessment_id=row.assessment_id,
        extraction_exists=bool(row.extraction_exists),
        venue=row.venue,
        issn=row.issn,
        publication_types=tuple(json.loads(row.publication_types or "[]")),
        aliases=tuple(Alias(scheme, value) for scheme, value in json.loads(row.aliases)),
    )


def progress_facts(
    db: Database,
    paper_ids: tuple[str, ...],
    topic_id: str,
    topic_hash: str,
    *,
    anchor_dois: tuple[str, ...] = (),
    semantic_hash: str = "",
    policy_hash: str = "",
) -> tuple[PaperFact, ...]:
    statement = text(_FACTS).bindparams(
        paper_ids=json.dumps(paper_ids),
        topic_id=topic_id,
        topic_hash=topic_hash,
        anchor_dois=json.dumps(anchor_dois),
        semantic_hash=semantic_hash,
        policy_hash=policy_hash,
    )
    return tuple(_fact(row) for row in db.fetch(statement))
