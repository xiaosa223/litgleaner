"""Validate durable source captures offline and optionally resolve their paper records."""

from collections.abc import Mapping
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path

from litgleaner.adapters.common.capture import replay_inputs
from litgleaner.adapters.common.source_replay import (
    OFFLINE_CREDENTIAL,
    RecordedInputs,
    ReplayMismatch,
    verify_inputs,
)
from litgleaner.application import replay
from litgleaner.application.replay import SOURCE_DECODER_VERSION, ReplayOutcome, ReplayReport
from litgleaner.bootstrap import SOURCES
from litgleaner.bootstrap_args import BuildArgs
from litgleaner.domain.paper import SourceRecord
from litgleaner.domain.query import query_from_payload
from litgleaner.ports.blobstore import BlobStore
from litgleaner.ports.source_capture import CaptureAttempt, CapturedInput
from litgleaner.ports.store import Store

__all__ = ["SOURCE_DECODER_VERSION", "ReplayOutcome", "ReplayReport", "replay_sources"]


@dataclass(frozen=True)
class _OfflineSecrets:
    flags: Mapping[str, bool]

    def get(self, name: str) -> str | None:
        if name not in self.flags:
            raise ReplayMismatch("适配器需要未录制的认证状态")
        return OFFLINE_CREDENTIAL if self.flags[name] else None

    def set(self, name: str, value: str) -> None:
        raise ReplayMismatch("离线解析禁止写入凭据")

    def delete(self, name: str) -> None:
        raise ReplayMismatch("离线解析禁止写入凭据")


def _decode(
    attempt: CaptureAttempt, inputs: tuple[tuple[str, bytes], ...]
) -> tuple[SourceRecord, ...]:
    recipe = attempt.recipe
    if recipe is None or recipe.adapter not in SOURCES:
        raise ReplayMismatch("缺少可重放的来源配置")
    query = query_from_payload(attempt.query)
    if query.hash != attempt.query_hash or query.model_dump(mode="json") != attempt.query:
        raise ReplayMismatch("录制的查询与查询摘要不匹配")
    if not set(recipe.option_fields) <= recipe.options.keys():
        raise ReplayMismatch("录制的来源选项不完整")
    args = BuildArgs(
        attempt.source,
        recipe.options,
        Path("."),
        dict.fromkeys(recipe.credentials, ""),
        secrets=_OfflineSecrets(recipe.credentials),
        contact_email=recipe.contact,
    )
    with ExitStack() as resources:
        recording = RecordedInputs(attempt, inputs, resources)
        with replay_inputs(recording):
            source = SOURCES[recipe.adapter](args)
            if dict(recipe.credentials) != args.seen:
                raise ReplayMismatch("适配器认证状态与录制不匹配")
            result = source.fetch(query, attempt.cursor)
        recording.finish()
    return result.records


def replay_sources(
    store: Store,
    blobs: BlobStore,
    source: str,
    since: str | None = None,
    *,
    dry_run: bool = True,
    decoder_version: str = SOURCE_DECODER_VERSION,
) -> ReplayReport:
    def decode(
        attempt: CaptureAttempt, items: tuple[CapturedInput, ...]
    ) -> tuple[SourceRecord, ...]:
        return _decode(attempt, verify_inputs(attempt, items, blobs))

    return replay.replay_sources(
        store, decode, source, since, dry_run=dry_run, decoder_version=decoder_version
    )
