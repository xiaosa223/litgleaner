"""Preflight all source captures before a read-only report or atomic paper resolution."""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from litgleaner.application.stages.discover import resolve_record
from litgleaner.domain.paper import SourceRecord
from litgleaner.ports.source_capture import (
    CaptureAttempt,
    CapturedInput,
    CapturePurpose,
    ReplayMismatch,
)
from litgleaner.ports.store import Store

SOURCE_DECODER_VERSION = "source-v1"
ReplayStatus = Literal["validated", "replayed", "skipped", "failed"]
SourceDecoder = Callable[[CaptureAttempt, tuple[CapturedInput, ...]], tuple[SourceRecord, ...]]


@dataclass(frozen=True)
class ReplayOutcome:
    attempt_id: str
    purpose: CapturePurpose
    status: ReplayStatus
    reason: str | None = None


@dataclass(frozen=True)
class ReplayReport:
    source: str
    since: str | None
    decoder_version: str
    dry_run: bool
    outcomes: tuple[ReplayOutcome, ...]


@dataclass(frozen=True)
class _Prepared:
    attempt: CaptureAttempt
    inputs: tuple[CapturedInput, ...]
    records: tuple[SourceRecord, ...]


def _outcome(
    attempt: CaptureAttempt, status: ReplayStatus, reason: str | None = None
) -> ReplayOutcome:
    return ReplayOutcome(attempt.id, attempt.scope.purpose, status, reason)


def _execute(
    store: Store, prepared: list[_Prepared], decoder_version: str
) -> dict[str, ReplayOutcome]:
    repo = store.source_captures
    outcomes = {}
    now = datetime.now(UTC).isoformat()
    with store.atomic():
        for capture in prepared:
            attempt = capture.attempt
            if repo.get(attempt.id) != attempt or repo.inputs(attempt.id) != capture.inputs:
                raise ReplayMismatch(f"录制 {attempt.id} 在校验期间发生变更")
        for capture in prepared:
            attempt = capture.attempt
            if repo.replay_completed(attempt.id, decoder_version):
                outcome = _outcome(attempt, "skipped", "此解码版本已完成")
            else:
                for record in capture.records:
                    resolve_record(store.papers, record, now)
                repo.complete_replay(attempt.id, decoder_version, now)
                outcome = _outcome(attempt, "replayed")
            outcomes[attempt.id] = outcome
    return outcomes


def replay_sources(
    store: Store,
    decode: SourceDecoder,
    source: str,
    since: str | None = None,
    *,
    dry_run: bool = True,
    decoder_version: str = SOURCE_DECODER_VERSION,
) -> ReplayReport:
    if not decoder_version.strip():
        raise ValueError("解码版本不能为空")
    repo = store.source_captures
    selected: list[CaptureAttempt] = []
    prepared: list[_Prepared] = []
    failures: dict[str, ReplayOutcome] = {}
    after = None
    while attempts := repo.list(source, since, after=after):
        selected.extend(attempts)
        for attempt in attempts:
            try:
                items = repo.inputs(attempt.id)
                records = decode(attempt, items)
            except Exception as error:
                reason = str(error) if isinstance(error, ReplayMismatch) else type(error).__name__
                failures[attempt.id] = _outcome(attempt, "failed", reason)
            else:
                prepared.append(_Prepared(attempt, items, records))
        after = attempts[-1].id
    if dry_run:
        outcomes = tuple(
            failures.get(attempt.id) or _outcome(attempt, "validated") for attempt in selected
        )
    elif failures:
        outcomes = tuple(
            failures.get(attempt.id) or _outcome(attempt, "skipped", "本次重放校验失败")
            for attempt in selected
        )
    else:
        executed = _execute(store, prepared, decoder_version) if prepared else {}
        outcomes = tuple(executed[attempt.id] for attempt in selected)
    return ReplayReport(source, since, decoder_version, dry_run, outcomes)
