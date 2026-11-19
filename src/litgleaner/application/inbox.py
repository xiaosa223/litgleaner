"""添加论文（第 12.8 节）：贴标识符，或上传 PDF。

- 元数据只来自信号源（按标识符查询），不经过模型；
  只有 PDF、找不到标识符时用文件名建条目，标明“元数据待补”。
- 对上的论文进入文库（待读），取全文不要求通过初筛（见 AcquireStage 的规划）；
  解析、提取照常由流水线完成。
- 按标识符查元数据在请求里同步完成，用户要等它才能打开论文；
  查询出错（网络、限流）时记为失败并说明原因。
"""

import hashlib
import logging
from dataclasses import replace
from pathlib import PurePath

from ulid import ULID

from litgleaner.application.context import AppContext
from litgleaner.application.documents import pdf_key
from litgleaner.application.memory_admission import register
from litgleaner.application.source_fetch import fetch, scopes
from litgleaner.application.stages.discover import resolve_record
from litgleaner.domain.errors import InvalidRequest, LitGleanerError, NotFound
from litgleaner.domain.identity import Alias
from litgleaner.domain.inbox import (
    ACCEPTED,
    Identified,
    InboxItem,
    InboxKind,
    InboxStatus,
    identify,
    lookup_query,
)
from litgleaner.domain.paper import SourceRecord
from litgleaner.ports.store import Artifact, FullTextState

logger = logging.getLogger(__name__)
MAX_PDF_BYTES = 100 * 1024 * 1024
USER_PROVIDER = "user"
USER_LICENSE = "user_supplied"
_PDF_MAGIC = b"%PDF-"
_NO_METADATA = f"元数据待补：PDF 首页没有找到 {ACCEPTED}，暂用文件名作标题"


def _lookup(ctx: AppContext, found: Identified, item: InboxItem) -> tuple[str | None, str | None]:
    """按标识符向信号源查元数据，返回（论文 ID，失败原因）。"""
    query = lookup_query(found)
    local = ctx.store.papers.find_ids_by_aliases((Alias(found.kind, found.value),))
    if len(local) == 1:
        return next(iter(local)), None
    available = tuple(s for s in ctx.sources.values() if type(query) in s.capabilities)
    planned = scopes(
        "inbox", _lookup_owner(found, item), [(s.name, query, None) for s in available]
    )
    errors: list[str] = []
    for source, scope in zip(available, planned, strict=True):
        try:
            result = fetch(ctx, source, query, None, scope)
        except LitGleanerError as error:
            logger.warning("信号源 %s 按标识符查询失败：%s", source.name, error)
            errors.append(f"{source.name}：{error}")
            continue
        if result.records:
            now = ctx.now_iso()
            with ctx.store.atomic():
                paper_id = resolve_record(ctx.store.papers, result.records[0], now)
                ctx.store.papers.record_sighting(paper_id, source.name, query.hash, None, now)
            return paper_id, None
    if errors:
        return None, "查询数据源出错，稍后再试：" + "；".join(errors)
    return None, f"已启用的数据源里查不到 {found.value}"  # 调用方据此提示


def _lookup_owner(found: Identified, item: InboxItem) -> dict[str, str | None]:
    return {
        "inbox_id": item.id,
        "inbox_kind": item.kind,
        "identifier_kind": found.kind,
        "identifier_value": found.value,
        "pdf_sha256": item.pdf_sha256,
        "fallback_title": _title_from_file(item.value) if item.kind == "pdf" else None,
        "selection": "first_nonempty_first_record",
    }


def _record(ctx: AppContext, kind: InboxKind, value: str, sha256: str | None) -> InboxItem:
    item = InboxItem(str(ULID()), kind, value, "pending", ctx.now_iso(), pdf_sha256=sha256)
    ctx.store.inbox.add(item)
    return item


def _finish(ctx: AppContext, item: InboxItem, paper_id: str | None, error: str | None) -> InboxItem:
    """对上论文就算完成（error 可以是“元数据待补”这样的说明）；没对上记为失败。"""
    status: InboxStatus = "done" if paper_id else "failed"
    now = ctx.now_iso()
    with ctx.store.atomic():
        ctx.store.inbox.finish(item.id, status, paper_id, error, now)
        if paper_id and ctx.store.reader.get_state(paper_id) is None:
            ctx.store.reader.set_state(paper_id, "queued", None, now)  # 进入文库：待读
        if paper_id:
            register(ctx, paper_id)
    found = ctx.store.inbox.get(item.id)
    if found is None:
        raise RuntimeError(f"收件箱条目写入后读不到：{item.id}")
    return found


def add_identifier(ctx: AppContext, text: str) -> InboxItem:
    found = identify(text)
    if found is None:
        raise InvalidRequest(f"认不出这是什么：请贴 {ACCEPTED}，或拖入 PDF")
    if found.kind == "url":
        raise InvalidRequest(f"暂时只认得出含 {ACCEPTED} 的链接；其他链接请下载 PDF 后拖入")
    item = _record(ctx, found.kind, found.value, None)
    paper_id, error = _lookup(ctx, found, item)
    return _finish(ctx, item, paper_id, error)


def _check_pdf(content: bytes) -> None:
    if len(content) > MAX_PDF_BYTES:
        raise InvalidRequest(f"文件超过 {MAX_PDF_BYTES // (1024 * 1024)} MB")
    if not content.startswith(_PDF_MAGIC):
        raise InvalidRequest("只能添加 PDF 文件：文件头不是 %PDF-")


def _title_from_file(file_name: str) -> str:
    stem = PurePath(file_name.replace("\\", "/")).stem.strip()
    return stem or "未命名论文"


def _paper_for_pdf(
    ctx: AppContext, file_name: str, identifier: str | None, item: InboxItem
) -> tuple[str | None, str | None]:
    found = identify(identifier) if identifier else None
    note = _NO_METADATA
    if found is not None and found.kind != "url":
        paper_id, error = _lookup(ctx, found, item)
        if paper_id:
            return paper_id, None
        note = f"元数据待补：首页找到 {found.value}，但{error}；暂用文件名作标题"
    return None, note


def _store_pdf(ctx: AppContext, paper_id: str, content: bytes, sha256: str) -> None:
    current = ctx.store.papers.get_fulltext(paper_id)
    if current and current.pdf_sha256:
        return
    now = ctx.now_iso()
    key = pdf_key(sha256)
    ctx.blobs.put(key, content)
    ctx.store.papers.add_artifact(
        Artifact(sha256, "pdf", key, len(content), USER_PROVIDER, USER_LICENSE), now
    )
    ctx.store.papers.save_fulltext(
        replace(
            current or FullTextState(paper_id, "available"),
            status="available",
            pdf_sha256=sha256,
            provider=USER_PROVIDER,
            license_basis=USER_LICENSE,
        ),
        now,
    )


def _check_target(ctx: AppContext, paper_id: str, sha256: str, identifier: str | None) -> None:
    if ctx.store.papers.get(paper_id) is None:
        raise NotFound("没有找到要补 PDF 的论文")
    owner = ctx.store.papers.paper_with_pdf(sha256)
    if owner and owner != paper_id:
        raise InvalidRequest("这个 PDF 已属于另一篇论文，请核对文件")
    current = ctx.store.papers.get_fulltext(paper_id)
    if current and current.pdf_sha256 and current.pdf_sha256 != sha256:
        raise InvalidRequest("这篇论文已经有另一份 PDF，请刷新后查看")
    found = identify(identifier) if identifier else None
    if found and found.kind != "url":
        alias = Alias(found.kind, found.value)
        known = {a for a in ctx.store.papers.aliases_of(paper_id) if a.scheme == alias.scheme}
        owners = ctx.store.papers.find_ids_by_aliases((alias,))
        if (known and alias not in known) or owners.difference({paper_id}):
            raise InvalidRequest(f"PDF 首页的标识符 {found.value} 与这篇论文不符，请核对文件")


def _attach_pdf(
    ctx: AppContext,
    paper_id: str,
    file_name: str,
    content: bytes,
    sha256: str,
    *,
    identifier: str | None,
) -> InboxItem:
    with ctx.store.atomic():
        _check_target(ctx, paper_id, sha256, identifier)
        if existing := ctx.store.inbox.completed_pdf(paper_id, sha256):
            current = ctx.store.papers.get_fulltext(paper_id)
            if current and current.pdf_sha256 == sha256:
                return existing
        _store_pdf(ctx, paper_id, content, sha256)
        item = InboxItem(
            str(ULID()),
            "pdf",
            file_name[:255],
            "done",
            ctx.now_iso(),
            paper_id=paper_id,
            pdf_sha256=sha256,
        )
        ctx.store.inbox.add(item)
        return item


def add_pdf(
    ctx: AppContext,
    file_name: str,
    content: bytes,
    identifier: str | None,
    *,
    paper_id: str | None = None,
) -> InboxItem:
    _check_pdf(content)
    sha256 = hashlib.sha256(content).hexdigest()
    if paper_id is not None:
        return _attach_pdf(ctx, paper_id, file_name, content, sha256, identifier=identifier)
    item = _record(ctx, "pdf", file_name[:255], sha256)
    if (existing := ctx.store.papers.paper_with_pdf(sha256)) is not None:
        return _finish(ctx, item, existing, None)
    paper_id, note = _paper_for_pdf(ctx, file_name, identifier, item)
    now = ctx.now_iso()
    with ctx.store.atomic():
        same_file = ctx.store.papers.paper_with_pdf(sha256)
        if same_file is not None:
            return _finish(ctx, item, same_file, None)
        if paper_id is None:
            record = SourceRecord(title=_title_from_file(file_name))
            paper_id = resolve_record(ctx.store.papers, record, now)
        _store_pdf(ctx, paper_id, content, sha256)
    return _finish(ctx, item, paper_id, note)
