"""文库与推荐所涉载体的开放指标同步（ADR 0026）。只写快照表，不进入算分。"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

from litgleaner.application.context import AppContext
from litgleaner.application.venue_board import VenueSyncSummary
from litgleaner.domain.errors import AuthFailed, InvalidRequest, LitGleanerError, RateLimited
from litgleaner.domain.venues import OpenVenueRecord, normalize_issn
from litgleaner.ports.venues import VenueDirectory

logger = logging.getLogger(__name__)
REFRESH = timedelta(days=30)
RETRY = timedelta(days=1)
_STOPPING = (AuthFailed, RateLimited)


@dataclass(frozen=True)
class VenueSyncStatus:
    enabled: bool
    source: str | None
    running: bool
    venues: int
    last_synced_at: str | None
    last_run: VenueSyncSummary | None


def _pending(ctx: AppContext) -> tuple[tuple[str, ...], int]:
    in_use = {issn for raw in ctx.store.venues.issns_in_use() if (issn := normalize_issn(raw))}
    fresh = ctx.store.venues.fresh_issns((ctx.clock() - REFRESH).isoformat())
    return tuple(sorted(in_use - fresh)), len(in_use & fresh)


def _fetch(
    ctx: AppContext, directory: VenueDirectory, issns: tuple[str, ...]
) -> tuple[tuple[OpenVenueRecord, ...], tuple[str, ...], tuple[str, ...]]:
    records: list[OpenVenueRecord] = []
    failed: list[str] = []
    errors: dict[str, None] = {}
    size = max(1, directory.batch_size)
    for start in range(0, len(issns), size):
        batch = issns[start : start + size]
        try:
            records.extend(directory.lookup(batch, ctx.now_iso()))
        except LitGleanerError as error:
            logger.warning("载体开放指标同步失败（%d 个 ISSN）：%s", len(batch), error)
            errors[str(error)] = None
            if isinstance(error, _STOPPING):
                failed.extend(issns[start:])
                break
            failed.extend(batch)
    return tuple(records), tuple(failed), tuple(errors)


def _run(ctx: AppContext, directory: VenueDirectory) -> VenueSyncSummary:
    started = ctx.now_iso()
    issns, skipped = _pending(ctx)
    records, failed, errors = _fetch(ctx, directory, issns)
    ctx.store.venues.save(records)
    return VenueSyncSummary(
        started_at=started,
        finished_at=ctx.now_iso(),
        requested=len(issns),
        skipped=skipped,
        updated=len(records),
        failed=failed,
        errors=errors,
    )


def sync(ctx: AppContext) -> VenueSyncSummary:
    directory = ctx.venue_directory
    if directory is None:
        raise InvalidRequest("未配置期刊开放指标来源，请在 app.yaml 的 venues 一节启用")
    if not ctx.venue_sync.begin():
        raise InvalidRequest("期刊开放指标正在同步，请稍后再看结果")
    summary: VenueSyncSummary | None = None
    try:
        summary = _run(ctx, directory)
        return summary
    finally:
        ctx.venue_sync.finish(summary)


def _recent(ctx: AppContext, moment: str | None, window: timedelta) -> bool:
    return moment is not None and ctx.clock() - datetime.fromisoformat(moment) < window


def sync_if_due(ctx: AppContext) -> VenueSyncSummary | None:
    if ctx.venue_directory is None or ctx.venue_sync.running:
        return None
    last = ctx.venue_sync.last
    if _recent(ctx, last.finished_at if last else None, RETRY):
        return None
    if last is None and _recent(ctx, ctx.store.venues.stats().latest_fetched_at, RETRY):
        return None
    if not _pending(ctx)[0]:
        return None
    return sync(ctx)


def status(ctx: AppContext) -> VenueSyncStatus:
    stats = ctx.store.venues.stats()
    directory = ctx.venue_directory
    return VenueSyncStatus(
        enabled=directory is not None,
        source=directory.name if directory else None,
        running=ctx.venue_sync.running,
        venues=stats.venues,
        last_synced_at=stats.latest_fetched_at,
        last_run=ctx.venue_sync.last,
    )
