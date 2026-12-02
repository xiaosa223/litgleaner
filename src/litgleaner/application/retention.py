from collections import defaultdict
from contextlib import nullcontext
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from litgleaner.application.documents import pdf_key
from litgleaner.domain.errors import LitGleanerError
from litgleaner.domain.retention import RetentionPolicy
from litgleaner.ports.retention import (
    RetentionFiles,
    RetentionSnapshot,
    RetentionStore,
    StoredArtifact,
    StoredFulltext,
)

_NAMESPACES = {
    "pdf": {"pdf"},
    "doc": {"doc"},
    "raw": {"raw", "survey_raw"},
    "parser_raw": {"parser_raw"},
    "translated": {"translated"},
    "translated_pdf": {"translated"},
    "principle_gif": {"principle"},
}


@dataclass(frozen=True)
class GCCandidate:
    key: str
    kind: str
    size: int


@dataclass(frozen=True)
class GCReport:
    dry_run: bool
    candidates: tuple[GCCandidate, ...]
    deleted: tuple[GCCandidate, ...] = ()
    failures: tuple[tuple[str, str], ...] = ()

    @property
    def candidate_bytes(self) -> int:
        return sum(item.size for item in self.candidates)

    @property
    def deleted_bytes(self) -> int:
        return sum(item.size for item in self.deleted)


@dataclass(frozen=True)
class _Removal:
    records: tuple[StoredArtifact, ...]
    owner_ids: frozenset[str]
    tokens: frozenset[str]


def _timestamp(value: str | None) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(value) if value else None
    except ValueError:
        return None
    return parsed if parsed is not None and parsed.tzinfo is not None else None


def _old_enough(value: str, days: int | None, now: datetime) -> bool:
    timestamp = _timestamp(value)
    return days is not None and timestamp is not None and now - timestamp >= timedelta(days=days)


def _protected_papers(snapshot: RetentionSnapshot) -> frozenset[str]:
    return snapshot.protected_papers | snapshot.must_read | snapshot.library_entries


def _owners(
    item: StoredArtifact,
    by_pdf: dict[str, list[StoredFulltext]],
    by_doc: dict[str, list[StoredFulltext]],
    by_input: dict[str, list[StoredFulltext]],
) -> list[StoredFulltext]:
    if item.kind == "doc":
        return by_doc.get(item.key, [])
    if item.kind == "principle_gif":
        paper_id = item.key.split("/")[1]
        return [
            state for states in by_doc.values() for state in states if state.paper_id == paper_id
        ]
    if item.kind == "parser_raw":
        doc_key = item.key.replace("parser_raw/", "doc/", 1).removesuffix(".zst") + ".json.zst"
        owners = (*by_doc.get(doc_key, ()), *by_input.get(item.sha256, ()))
        return list(dict.fromkeys(owners))
    return by_pdf.get(_pdf_digest(item), [])


def _pdf_digest(item: StoredArtifact) -> str:
    if item.kind in {"translated", "translated_pdf"}:
        return item.key.rsplit("/", 1)[-1].split(".", 1)[0]
    return item.sha256


def _eligible(
    item: StoredArtifact,
    owners: list[StoredFulltext],
    policy: RetentionPolicy,
    now: datetime,
) -> bool:
    if (
        item.pinned
        or item.key.partition("/")[0] not in _NAMESPACES.get(item.kind, set())
        or (item.kind == "pdf" and item.key != pdf_key(item.sha256))
    ):
        return False
    if item.expires_at is not None:
        deadline = _timestamp(item.expires_at)
        if deadline is None or deadline > now:
            return False
    days = {
        "raw": policy.raw_days,
        "parser_raw": policy.parser_raw_days,
        "pdf": policy.pdf_days,
        "translated": policy.pdf_days,
        "translated_pdf": policy.pdf_days,
        "principle_gif": policy.principle_gif_days,
        "doc": policy.doc_days,
    }[item.kind]
    if not _old_enough(item.created_at, days, now):
        return False
    if item.kind in {"raw", "parser_raw"}:
        return True
    return bool(owners or item.expires_at) and all(
        _old_enough(owner.updated_at, days, now) for owner in owners
    )


def _group(
    snapshot: RetentionSnapshot, raw_artifacts: tuple[StoredArtifact, ...]
) -> dict[str, list[StoredArtifact]]:
    records: dict[str, list[StoredArtifact]] = defaultdict(list)
    for item in snapshot.artifacts:
        records[item.key].append(item)
    for item in raw_artifacts:
        records.setdefault(item.key, [item])
    return records


def _removal(
    records: list[StoredArtifact],
    *,
    owners: list[list[StoredFulltext]],
    snapshot: RetentionSnapshot,
    policy: RetentionPolicy,
    now: datetime,
    protected: frozenset[str],
) -> _Removal | None:
    tokens = {records[0].key}
    owner_ids = set(snapshot.raw_papers.get(records[0].key, ()))
    tokens.update(owner_ids)
    for item, paper_refs in zip(records, owners, strict=True):
        if not _eligible(item, paper_refs, policy, now):
            return None
        tokens.update((item.sha256, _pdf_digest(item)))
        for owner in paper_refs:
            owner_ids.add(owner.paper_id)
            tokens.update(
                value
                for value in (owner.paper_id, owner.pdf_sha256, owner.source_sha256, owner.doc_key)
                if value
            )
    if owner_ids.intersection(protected) or tokens.intersection(
        snapshot.protected_digests | snapshot.job_references
    ):
        return None
    return _Removal(tuple(records), frozenset(owner_ids), frozenset(tokens))


def _keep_translation_inputs(
    removals: dict[str, _Removal],
    artifacts: tuple[StoredArtifact, ...],
    by_pdf: dict[str, list[StoredFulltext]],
) -> None:
    for artifact in artifacts:
        if artifact.kind not in {"translated", "translated_pdf"} or artifact.key in removals:
            continue
        digest = _pdf_digest(artifact)
        removals.pop(pdf_key(digest), None)
        if artifact.kind == "translated_pdf":
            for owner in by_pdf.get(digest, ()):
                if owner.doc_key:
                    removals.pop(owner.doc_key, None)


def _removals(
    snapshot: RetentionSnapshot,
    policy: RetentionPolicy,
    now: datetime,
    raw_artifacts: tuple[StoredArtifact, ...],
    *,
    authorized_keys: frozenset[str] = frozenset(),
) -> dict[str, _Removal]:
    if snapshot.unscoped_jobs:
        return {}
    by_pdf: dict[str, list[StoredFulltext]] = defaultdict(list)
    by_doc: dict[str, list[StoredFulltext]] = defaultdict(list)
    by_input: dict[str, list[StoredFulltext]] = defaultdict(list)
    for owner in snapshot.fulltexts:
        if owner.pdf_sha256:
            by_pdf[owner.pdf_sha256].append(owner)
            by_input[owner.pdf_sha256].append(owner)
        if owner.doc_key:
            by_doc[owner.doc_key].append(owner)
        if owner.source_sha256:
            by_input[owner.source_sha256].append(owner)

    removals = {}
    protected = _protected_papers(snapshot)
    for key, records in sorted(_group(snapshot, raw_artifacts).items()):
        if key in snapshot.protected_keys:
            continue
        removal = _removal(
            records,
            owners=[_owners(item, by_pdf, by_doc, by_input) for item in records],
            snapshot=snapshot,
            policy=policy,
            now=now,
            protected=protected,
        )
        if removal is not None:
            if (
                not removal.owner_ids
                and snapshot.job_references
                and key not in authorized_keys
                and any(item.expires_at for item in removal.records)
            ):
                continue
            removals[key] = removal
    _keep_translation_inputs(removals, snapshot.artifacts, by_pdf)
    return removals


def collect(
    store: RetentionStore,
    files: RetentionFiles,
    policy: RetentionPolicy,
    *,
    now: datetime,
    dry_run: bool = True,
) -> GCReport:
    if now.tzinfo is None:
        raise ValueError("GC requires a timezone-aware timestamp")
    timestamp = now.astimezone(UTC).isoformat()
    failures: list[tuple[str, str]] = []
    candidates: dict[str, GCCandidate] = {}
    raw = files.raw_artifacts()
    with store.atomic() if not dry_run else nullcontext():
        planned = _removals(store.snapshot(), policy, now, raw)
        for key, entry in planned.items():
            try:
                candidates[key] = GCCandidate(key, entry.records[0].kind, files.size(key))
            except (LitGleanerError, OSError, ValueError) as error:
                failures.append((key, str(error)))
        if not dry_run and candidates:
            store.detach(
                tuple(item for key in candidates for item in planned[key].records), timestamp
            )
    if dry_run or not candidates:
        return GCReport(dry_run, tuple(candidates.values()), failures=tuple(failures))

    deleted, deletion_failures = _execute(
        store, files, policy, now, planned=planned, candidates=candidates
    )
    return GCReport(False, tuple(candidates.values()), deleted, (*failures, *deletion_failures))


def _execute(
    store: RetentionStore,
    files: RetentionFiles,
    policy: RetentionPolicy,
    now: datetime,
    *,
    planned: dict[str, _Removal],
    candidates: dict[str, GCCandidate],
) -> tuple[tuple[GCCandidate, ...], tuple[tuple[str, str], ...]]:
    deleted: list[GCCandidate] = []
    failures: list[tuple[str, str]] = []
    raw = files.raw_artifacts()
    with store.atomic():
        current = store.snapshot()
        protected = _protected_papers(current)
        eligible = _removals(current, policy, now, raw, authorized_keys=frozenset(candidates))
        for key, candidate in candidates.items():
            previous = planned[key]
            removal = eligible.get(key)
            if (
                removal is None
                or removal.owner_ids - previous.owner_ids
                or previous.owner_ids.intersection(protected)
                or previous.tokens.intersection(current.job_references)
            ):
                failures.append((key, "保留条件已变化，请重新预览"))
                continue
            try:
                size = files.size(key)
                files.delete(key)
            except (LitGleanerError, OSError, ValueError) as error:
                failures.append((key, str(error)))
                continue
            for item in removal.records:
                store.forget(item)
            deleted.append(GCCandidate(candidate.key, candidate.kind, size))
    return tuple(deleted), tuple(failures)
