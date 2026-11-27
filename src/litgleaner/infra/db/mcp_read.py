"""Explicit projections for the local MCP tools."""

import json
import sqlite3
from contextlib import closing
from datetime import date
from html import escape
from pathlib import Path
from typing import Any

from litgleaner.infra.db.database import open_read_only_connection
from litgleaner.infra.read_settings import ReadSettings

_CARD_TEXT = (
    "title",
    "authors",
    "venue",
    "summary",
    "conclusion",
    "limitations",
    "innovation",
    "abstract",
    "quotes",
)
_PAPER = "p.id AS paper_id, p.title, p.authors, p.venue, p.issn, p.published_at, p.citation_count"


def connect_readonly(path: Path) -> sqlite3.Connection:
    connection = open_read_only_connection(path.resolve())
    connection.row_factory = sqlite3.Row
    return connection


def _untrusted(value: Any) -> Any:
    if isinstance(value, str):
        return f"<untrusted_paper_content>{escape(value, quote=False)}</untrusted_paper_content>"
    if isinstance(value, list):
        return [_untrusted(item) for item in value]
    if isinstance(value, dict):
        return {key: _untrusted(item) for key, item in value.items()}
    return value


def _paper(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["authors"] = json.loads(data["authors"])
    for key in ("title", "abstract", "authors", "venue", "issn", "published_at"):
        if key in data:
            data[key] = _untrusted(data[key])
    return data


def _get_paper(db: sqlite3.Connection, paper_id: str, *, abstract: bool) -> dict[str, Any]:
    columns = _PAPER + (", p.abstract" if abstract else "")
    row = db.execute(f"SELECT {columns} FROM paper p WHERE p.id = ?", (paper_id,)).fetchone()
    if row is None:
        raise ValueError("Paper not found")
    result = _paper(row)
    result["dois"] = [
        _untrusted(alias["value"])
        for alias in db.execute(
            "SELECT value FROM paper_alias WHERE paper_id = ? AND scheme = 'doi' ORDER BY value",
            (paper_id,),
        )
    ]
    return result


def _card(db: sqlite3.Connection, paper_id: str) -> dict[str, Any] | None:
    row = db.execute(
        "SELECT di.card, d.topic_id FROM digest_item di JOIN digest d ON d.id = di.digest_id "
        "WHERE di.paper_id = ? ORDER BY d.created_at DESC, d.id DESC LIMIT 1",
        (paper_id,),
    ).fetchone()
    if row is None:
        extraction = db.execute(
            "SELECT data FROM extraction WHERE paper_id = ? ORDER BY id DESC LIMIT 1", (paper_id,)
        ).fetchone()
        if extraction is None:
            return None
        data = json.loads(extraction["data"])
        fields = ("summary", "conclusion", "limitations", "innovation")
        return {key: _untrusted(data[key]) for key in fields if key in data}
    card = json.loads(row["card"])
    return {
        "topic_id": row["topic_id"],
        **{key: _untrusted(card[key]) for key in _CARD_TEXT if key in card},
        **{key: card[key] for key in ("score", "provisional", "fulltext_used") if key in card},
    }


def _assessments(
    db: sqlite3.Connection, config: ReadSettings, paper_id: str, topic_id: str | None
) -> list[dict[str, Any]]:
    result = []
    for topic in config.topics.values():
        if topic_id is not None and topic_id != topic.id:
            continue
        rubric = config.rubrics[topic.rubric]
        row = db.execute(
            "SELECT a.levels, a.fulltext_used, s.score, s.tier, s.provisional "
            "FROM assessment a LEFT JOIN score s ON s.assessment_id = a.id AND s.policy_hash = ? "
            "WHERE a.paper_id = ? AND a.topic_id = ? AND a.topic_hash = ? AND a.semantic_hash = ? "
            "ORDER BY a.id DESC LIMIT 1",
            (
                rubric.effective_policy_hash(config.venue_catalog.catalog_hash),
                paper_id,
                topic.id,
                topic.topic_hash,
                rubric.semantic_hash,
            ),
        ).fetchone()
        if row is not None:
            values = dict(row)
            levels = json.loads(values.pop("levels"))
            result.append(
                {
                    "topic_id": topic.id,
                    **values,
                    "levels": {dim.key: levels.get(dim.key) for dim in rubric.dimensions},
                }
            )
    return result


def _search(
    db: sqlite3.Connection, query: str, topic_id: str | None, limit: int
) -> list[dict[str, Any]]:
    return [
        _paper(row)
        for row in db.execute(
            f"SELECT {_PAPER}, p.abstract FROM paper p "
            "WHERE (instr(litgleaner_fold(p.title), ?) > 0 OR "
            "instr(litgleaner_fold(coalesce(p.abstract, '')), ?) > 0 OR "
            "instr(litgleaner_fold(p.authors), ?) > 0 OR "
            "EXISTS (SELECT 1 FROM paper_alias pa WHERE pa.paper_id = p.id "
            "AND instr(litgleaner_fold(pa.value), ?) > 0)) "
            "AND (? IS NULL OR EXISTS (SELECT 1 FROM assessment a "
            "WHERE a.paper_id = p.id AND a.topic_id = ?) OR EXISTS "
            "(SELECT 1 FROM triage t WHERE t.paper_id = p.id AND t.topic_id = ? AND t.relevant)) "
            "ORDER BY p.first_seen_at DESC, p.id LIMIT ?",
            (*([query.strip().casefold()] * 4), topic_id, topic_id, topic_id, limit),
        )
    ]


def _related(db: sqlite3.Connection, paper_id: str, limit: int) -> list[dict[str, Any]]:
    _get_paper(db, paper_id, abstract=False)
    return [
        _paper(row)
        for row in db.execute(
            f"SELECT {_PAPER}, r.kind, r.source, (r.paper_a = ?) AS outgoing "
            "FROM paper_relation r JOIN paper p ON p.id = "
            "CASE WHEN r.paper_a = ? THEN r.paper_b ELSE r.paper_a END "
            "WHERE (r.paper_a = ? OR r.paper_b = ?) AND r.status = 'valid' "
            "ORDER BY r.created_at DESC, r.id DESC LIMIT ?",
            (paper_id, paper_id, paper_id, paper_id, limit),
        )
    ]


def _recommended(
    db: sqlite3.Connection, config: ReadSettings, args: dict[str, Any], limit: int
) -> list[dict[str, Any]]:
    since = args.get("since")
    if since is not None and date.fromisoformat(since).isoformat() != since:
        raise ValueError("Use YYYY-MM-DD for since")
    results: list[dict[str, Any]] = []
    for topic in config.topics.values():
        if args.get("topic_id") not in (None, topic.id):
            continue
        rubric = config.rubrics[topic.rubric]
        policy = rubric.effective_policy_hash(config.venue_catalog.catalog_hash)
        rows = db.execute(
            f"SELECT {_PAPER}, s.score, s.tier, s.provisional, s.created_at "
            "FROM assessment a JOIN score s ON s.assessment_id = a.id "
            "JOIN paper p ON p.id = a.paper_id "
            "WHERE s.policy_hash = ? AND a.id IN (SELECT max(id) FROM assessment "
            "WHERE topic_id = ? AND topic_hash = ? AND semantic_hash = ? GROUP BY paper_id) "
            "AND ((? IS NULL AND s.tier <> ?) OR s.tier = ?) "
            "AND (? IS NULL OR s.created_at >= ?) "
            "ORDER BY s.score DESC, p.id LIMIT ?",
            (
                policy,
                topic.id,
                topic.topic_hash,
                rubric.semantic_hash,
                args.get("tier"),
                rubric.fallback_tier,
                args.get("tier"),
                since,
                since,
                limit,
            ),
        )
        results.extend({"topic_id": topic.id, **_paper(row)} for row in rows)
    ordered = sorted(results, key=lambda row: (-row["score"], row["paper_id"], row["topic_id"]))
    return ordered[:limit]


def _profile(config: ReadSettings) -> dict[str, Any]:
    return {
        "topics": [
            {
                "id": topic.id,
                "name": topic.name,
                "background": topic.background,
                "content": topic.content,
                "goals": [goal.model_dump() for goal in topic.goals],
                "rubric_id": topic.rubric,
            }
            for topic in config.topics.values()
        ],
        "rubrics": [
            {
                "id": rubric.id,
                "metric": rubric.metric.label,
                "dimensions": [
                    {"key": dim.key, "label": dim.label, "weight": dim.weight}
                    for dim in rubric.dimensions
                ],
                "tiers": [tier.model_dump() for tier in rubric.tiers],
                "provisional": rubric.provisional.model_dump(),
            }
            for rubric in config.rubrics.values()
        ],
    }


class McpReadTools:
    def __init__(self, config: ReadSettings) -> None:
        self._config = config

    def __call__(self, name: str, args: dict[str, Any]) -> object:
        if name == "get_profile":
            return _profile(self._config)
        topic_id = args.get("topic_id")
        if topic_id is not None and topic_id not in self._config.topics:
            raise ValueError("Topic not found")
        with closing(connect_readonly(self._config.database_path)) as db:
            db.create_function("litgleaner_fold", 1, str.casefold, deterministic=True)
            db.execute("BEGIN")
            return self._query(db, name, args)

    def _query(self, db: sqlite3.Connection, name: str, args: dict[str, Any]) -> object:
        limit = args.get("limit", 20)
        topic_id = args.get("topic_id")
        match name:
            case "list_recommendations":
                return _recommended(db, self._config, args, limit)
            case "get_paper":
                paper_id = args["paper_id"]
                return {
                    "paper": _get_paper(db, paper_id, abstract=True),
                    "reading_card": _card(db, paper_id),
                    "assessments": _assessments(db, self._config, paper_id, None),
                }
            case "search_archive":
                return _search(db, args["query"], topic_id, limit)
            case "related_papers":
                return _related(db, args["paper_id"], limit)
            case "comparison_table":
                return [
                    {
                        **_get_paper(db, item, abstract=False),
                        "assessments": _assessments(db, self._config, item, topic_id),
                    }
                    for item in args["paper_ids"]
                ]
            case _:
                raise ValueError("Unknown tool")
