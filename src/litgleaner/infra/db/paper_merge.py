import json
from collections.abc import Callable, Iterable, Mapping
from dataclasses import asdict, replace
from itertools import batched
from math import ceil, floor
from typing import Any, Literal

from pydantic import ValidationError
from sqlalchemy import ColumnElement, Row, delete, func, or_, select, update
from sqlalchemy.dialects.sqlite import insert

from litgleaner.domain.base import FrozenModel
from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.identity import (
    FUZZY_TITLE_THRESHOLD,
    MIN_TITLE_KEY_LENGTH,
    ExistingPaper,
    MergeCandidateStatus,
    MergeDecision,
    PaperMergeCandidate,
)
from litgleaner.infra.db.database import Database
from litgleaner.infra.db.schema import merge_candidate, paper, paper_alias, sighting

MergeAudit = Callable[[str, str, str, Mapping[str, Any], str], None]


def _candidate(row: Row[Any]) -> PaperMergeCandidate:
    return PaperMergeCandidate(
        id=row.id,
        source_paper_id=row.source_paper_id,
        target_paper_id=row.target_paper_id,
        reason=row.reason,
        score=row.score,
        created_at=row.created_at,
        status=row.status,
        decided_at=row.decided_at,
        detail=json.loads(row.detail) if row.detail is not None else None,
    )


class SqlPaperMergeRepo:
    def __init__(self, db: Database) -> None:
        self._db = db

    def neighbors(self, key: str, *, fuzzy: bool) -> tuple[ExistingPaper, ...]:
        condition: ColumnElement[bool]
        if fuzzy:
            ratio = FUZZY_TITLE_THRESHOLD / (2 - FUZZY_TITLE_THRESHOLD)
            lower = max(MIN_TITLE_KEY_LENGTH, floor(len(key) * ratio))
            upper = ceil(len(key) / ratio)
            condition = func.length(paper.c.title_key).between(lower, upper)
        else:
            condition = paper.c.title_key == key
        rows = self._db.fetch(
            select(paper.c.id, paper.c.authors, paper.c.title_key, paper.c.published_at)
            .where(condition)
            .order_by(paper.c.title_key != key, paper.c.id)
        )
        canonical = self._canonical_targets()
        neighbors: dict[str, ExistingPaper] = {}
        for row in rows:
            paper_id = canonical.get(row.id, row.id)
            neighbors.setdefault(
                paper_id,
                ExistingPaper(
                    paper_id, tuple(json.loads(row.authors)), row.title_key, row.published_at
                ),
            )
        return tuple(neighbors.values())

    def _canonical_targets(self) -> dict[str, str]:
        rows = self._db.fetch(
            select(merge_candidate.c.source_paper_id, merge_candidate.c.target_paper_id).where(
                merge_candidate.c.status == "accepted"
            )
        )
        direct: dict[str, str] = {}
        for row in rows:
            if row.source_paper_id in direct and direct[row.source_paper_id] != row.target_paper_id:
                raise InvalidRequest("论文存在冲突的合并目标，请先撤销冲突的合并")
            direct[row.source_paper_id] = row.target_paper_id
        canonical: dict[str, str] = {}
        for source in direct:
            path: set[str] = set()
            current = source
            while current in direct:
                if current in path:
                    raise InvalidRequest("论文合并存在循环，请先撤销循环中的合并")
                path.add(current)
                current = direct[current]
            canonical[source] = current
        return canonical

    def add(self, candidate: PaperMergeCandidate) -> bool:
        values = asdict(candidate)
        values["detail"] = json.dumps(candidate.detail) if candidate.detail is not None else None
        return bool(self._db.write(insert(merge_candidate).values(values).on_conflict_do_nothing()))

    def list(
        self, *, status: MergeCandidateStatus | None = "pending"
    ) -> tuple[PaperMergeCandidate, ...]:
        statement = select(merge_candidate)
        if status is not None:
            statement = statement.where(merge_candidate.c.status == status)
        rows = self._db.fetch(
            statement.order_by(merge_candidate.c.created_at, merge_candidate.c.id)
        )
        return tuple(map(_candidate, rows))

    def decide(
        self, candidate_id: str, decision: MergeDecision, now: str, audit: MergeAudit
    ) -> PaperMergeCandidate | None:
        if decision not in ("accepted", "rejected"):
            raise InvalidRequest("论文合并候选的决定只能是 accepted 或 rejected")
        with self._db.atomic():
            candidate = self._get(candidate_id)
            if candidate is None:
                return None
            if candidate.status == decision:
                return candidate
            if candidate.status != "pending":
                raise InvalidRequest("论文合并候选已处理")
            if decision == "accepted":
                canonical = self._canonical_targets()
                if candidate.source_paper_id in canonical or candidate.target_paper_id in canonical:
                    raise InvalidRequest("论文已被并入其他论文，请先撤销此前的合并")
                detail = consolidate(self._db, candidate, self._active(candidate))
                candidate = replace(candidate, detail=detail)
            return self._save(candidate, decision, now, audit)

    def undo(self, candidate_id: str, now: str, audit: MergeAudit) -> PaperMergeCandidate | None:
        with self._db.atomic():
            candidate = self._get(candidate_id)
            if candidate is None or candidate.status == "undone":
                return candidate
            if candidate.status != "accepted":
                raise InvalidRequest("只能撤销已接受的论文合并")
            restore(self._db, candidate, self._active(candidate))
            return self._save(candidate, "undone", now, audit)

    def _get(self, candidate_id: str) -> PaperMergeCandidate | None:
        rows = self._db.fetch(select(merge_candidate).where(merge_candidate.c.id == candidate_id))
        return _candidate(rows[0]) if rows else None

    def _active(self, candidate: PaperMergeCandidate) -> frozenset[str]:
        endpoints = (candidate.source_paper_id, candidate.target_paper_id)
        rows = self._db.fetch(
            select(merge_candidate.c.id).where(
                merge_candidate.c.id != candidate.id,
                merge_candidate.c.status == "accepted",
                or_(
                    merge_candidate.c.source_paper_id.in_(endpoints),
                    merge_candidate.c.target_paper_id.in_(endpoints),
                ),
            )
        )
        return frozenset(row.id for row in rows)

    def _save(
        self,
        candidate: PaperMergeCandidate,
        status: MergeCandidateStatus,
        now: str,
        audit: MergeAudit,
    ) -> PaperMergeCandidate:
        self._db.write(
            update(merge_candidate)
            .where(merge_candidate.c.id == candidate.id)
            .values(
                status=status,
                decided_at=now,
                detail=json.dumps(candidate.detail) if candidate.detail is not None else None,
            )
        )
        audit(
            candidate.target_paper_id,
            "candidate_decision",
            status,
            {
                "candidate_id": candidate.id,
                "source_paper_id": candidate.source_paper_id,
                "target_paper_id": candidate.target_paper_id,
            },
            now,
        )
        return replace(candidate, status=status, decided_at=now)


class _Sighting(FrozenModel):
    source: str
    query_hash: str
    raw_key: str | None
    first_seen_at: str
    last_seen_at: str

    @property
    def key(self) -> tuple[str, str]:
        return self.source, self.query_hash


class _IdentityFacts(FrozenModel):
    aliases: tuple[tuple[str, str], ...] = ()
    sightings: tuple[_Sighting, ...] = ()


class _Receipt(FrozenModel):
    version: Literal[1] = 1
    source_before: _IdentityFacts
    target_before: _IdentityFacts
    target_after: _IdentityFacts
    prior_merges: tuple[str, ...]


def _facts(db: Database, paper_id: str) -> _IdentityFacts:
    aliases = db.fetch(
        select(paper_alias.c.scheme, paper_alias.c.value)
        .where(paper_alias.c.paper_id == paper_id)
        .order_by(paper_alias.c.scheme, paper_alias.c.value)
    )
    sightings = db.fetch(
        select(sighting)
        .where(sighting.c.paper_id == paper_id)
        .order_by(sighting.c.source, sighting.c.query_hash)
    )
    return _IdentityFacts(
        aliases=tuple((row.scheme, row.value) for row in aliases),
        sightings=tuple(
            _Sighting(
                source=row.source,
                query_hash=row.query_hash,
                raw_key=row.raw_key,
                first_seen_at=row.first_seen_at,
                last_seen_at=row.last_seen_at,
            )
            for row in sightings
        ),
    )


def _combined(source: _IdentityFacts, target: _IdentityFacts) -> _IdentityFacts:
    sightings = {item.key: item for item in target.sightings}
    for item in source.sightings:
        existing = sightings.get(item.key)
        if existing is None:
            sightings[item.key] = item
            continue
        latest = item if item.last_seen_at > existing.last_seen_at else existing
        sightings[item.key] = _Sighting(
            source=item.source,
            query_hash=item.query_hash,
            raw_key=latest.raw_key,
            first_seen_at=min(item.first_seen_at, existing.first_seen_at),
            last_seen_at=latest.last_seen_at,
        )
    return _IdentityFacts(
        aliases=tuple(sorted((*source.aliases, *target.aliases))),
        sightings=tuple(sightings[key] for key in sorted(sightings)),
    )


def _replace_sightings(db: Database, paper_id: str, items: Iterable[_Sighting]) -> None:
    db.write(delete(sighting).where(sighting.c.paper_id == paper_id))
    for batch in batched(items, 100):
        values = [dict(paper_id=paper_id, **item.model_dump()) for item in batch]
        db.write(sighting.insert().values(values))


def consolidate(
    db: Database, candidate: PaperMergeCandidate, prior_merges: frozenset[str]
) -> dict[str, Any]:
    source_id = candidate.source_paper_id
    target_id = candidate.target_paper_id
    source_before = _facts(db, source_id)
    target_before = _facts(db, target_id)
    target_after = _combined(source_before, target_before)
    db.write(
        update(paper_alias).where(paper_alias.c.paper_id == source_id).values(paper_id=target_id)
    )
    _replace_sightings(db, source_id, ())
    _replace_sightings(db, target_id, target_after.sightings)
    return _Receipt(
        source_before=source_before,
        target_before=target_before,
        target_after=target_after,
        prior_merges=tuple(sorted(prior_merges)),
    ).model_dump(mode="json")


def restore(db: Database, candidate: PaperMergeCandidate, active_merges: frozenset[str]) -> None:
    try:
        receipt = _Receipt.model_validate(candidate.detail)
    except ValidationError as exc:
        raise InvalidRequest("论文合并缺少有效的撤销记录") from exc
    if active_merges.difference(receipt.prior_merges):
        raise InvalidRequest("请先撤销涉及同一论文的后续合并")
    source_id = candidate.source_paper_id
    target_id = candidate.target_paper_id
    source_now = _facts(db, source_id)
    target_now = _facts(db, target_id)
    source_keys = {item.key for item in receipt.source_before.sightings}
    target_keys = {item.key for item in receipt.target_after.sightings}
    target_current = {item.key: item for item in target_now.sightings}
    if (
        source_now.aliases
        or target_now.aliases != receipt.target_after.aliases
        or any(item.key in source_keys for item in source_now.sightings)
        or any(target_current.get(item.key) != item for item in receipt.target_after.sightings)
    ):
        raise InvalidRequest("论文别名或发现记录在合并后已变化，无法撤销")
    for scheme, value in receipt.source_before.aliases:
        db.write(
            update(paper_alias)
            .where(paper_alias.c.scheme == scheme, paper_alias.c.value == value)
            .values(paper_id=source_id)
        )
    _replace_sightings(db, source_id, (*receipt.source_before.sightings, *source_now.sightings))
    new_target_sightings = tuple(
        item for item in target_now.sightings if item.key not in target_keys
    )
    _replace_sightings(db, target_id, (*receipt.target_before.sightings, *new_target_sightings))
