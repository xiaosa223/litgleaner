"""添加论文：核对标识符来源、保存本地 PDF 并登记待读。"""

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
from litgleaner.domain.identity import (
    Alias,
    normalize_doi,
    record_aliases,
    title_key,
    unwrap_line_hyphens,
)
from litgleaner.domain.inbox import (
    ACCEPTED,
    Identified,
    InboxItem,
    InboxKind,
    InboxStatus,
    PdfMetadata,
    identify,
    lookup_query,
)
from litgleaner.domain.paper import SourceRecord
from litgleaner.ports.fulltext import LicenseBasis
from litgleaner.ports.store import Artifact, FullTextState

logger = logging.getLogger(__name__)
MAX_PDF_BYTES = 100 * 1024 * 1024
USER_PROVIDER = "user"
USER_LICENSE: LicenseBasis = "user_supplied"
_PDF_MAGIC = b"%PDF-"
MIN_TITLE_KEY = 16


def _lookup(
    ctx: AppContext,
    found: Identified,
    item: InboxItem,
    *,
    fallback_title: str | None = None,
) -> tuple[str | None, str | None]:
    """按标识符向信号源查元数据，返回（论文 ID，失败原因）。"""
    query = lookup_query(found)
    alias = Alias(found.kind, found.value)
    local = ctx.store.papers.find_ids_by_aliases((alias,))
    if len(local) == 1:
        return next(iter(local)), None
    if local:
        return None, f"文库中有多篇论文使用 {found.value}"
    available = tuple(s for s in ctx.sources.values() if type(query) in s.capabilities)
    planned = scopes(
        "inbox",
        _lookup_owner(found, item, fallback_title),
        [(s.name, query, None) for s in available],
    )
    errors: list[str] = []
    for source, scope in zip(available, planned, strict=True):
        try:
            result = fetch(ctx, source, query, None, scope)
        except LitGleanerError as error:
            logger.warning("信号源 %s 按标识符查询失败：%s", source.name, error)
            errors.append(f"{source.name}：{error}")
            continue
        record = next((r for r in result.records if alias in record_aliases(r)), None)
        if record is not None:
            now = ctx.now_iso()
            with ctx.store.atomic():
                owners = ctx.store.papers.find_ids_by_aliases(record_aliases(record))
                if len(owners) > 1:
                    errors.append(f"{source.name}：返回的标识符对应多篇库内论文")
                    continue
                paper_id = resolve_record(ctx.store.papers, record, now)
                ctx.store.papers.record_sighting(paper_id, source.name, query.hash, None, now)
            return paper_id, None
    if errors:
        return None, "查询数据源出错，稍后再试：" + "；".join(errors)
    return None, f"已启用的数据源里查不到 {found.value}"  # 调用方据此提示


def _lookup_owner(
    found: Identified, item: InboxItem, fallback_title: str | None
) -> dict[str, str | None]:
    return {
        "inbox_id": item.id,
        "inbox_kind": item.kind,
        "identifier_kind": found.kind,
        "identifier_value": found.value,
        "pdf_sha256": item.pdf_sha256,
        "fallback_title": fallback_title,
        "selection": "first_record_with_matching_identifier",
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
    ctx: AppContext, metadata: PdfMetadata, item: InboxItem
) -> tuple[str | None, str | None]:
    if metadata.conflicting_identifiers:
        reason = "PDF 中的标识符互相冲突"
    elif metadata.identifier is None:
        reason = f"PDF 中未识别到 {ACCEPTED}"
    else:
        paper_id, error = _lookup(
            ctx,
            metadata.identifier,
            item,
            fallback_title=metadata.title or _title_from_file(item.value),
        )
        if paper_id:
            return paper_id, None
        reason = error or "来源未返回可核验的书目"
    fallback = "暂用 PDF 内嵌标题" if metadata.title else "暂用文件名作标题"
    return None, f"元数据待补：{reason}；{fallback}"


def _store_pdf(
    ctx: AppContext,
    paper_id: str,
    content: bytes,
    sha256: str,
    *,
    provider: str = USER_PROVIDER,
    license_basis: LicenseBasis = USER_LICENSE,
) -> None:
    current = ctx.store.papers.get_fulltext(paper_id)
    if current and current.pdf_sha256:
        return
    now = ctx.now_iso()
    key = pdf_key(sha256)
    ctx.blobs.put(key, content)
    ctx.store.papers.add_artifact(
        Artifact(sha256, "pdf", key, len(content), provider, license_basis), now
    )
    ctx.store.papers.save_fulltext(
        replace(
            current or FullTextState(paper_id, "available"),
            status="available",
            pdf_sha256=sha256,
            provider=provider,
            license_basis=license_basis,
        ),
        now,
    )


def _check_target(ctx: AppContext, paper_id: str, sha256: str, metadata: PdfMetadata) -> None:
    if ctx.store.papers.get(paper_id) is None:
        raise NotFound("没有找到要补 PDF 的论文")
    owner = ctx.store.papers.paper_with_pdf(sha256)
    if owner and owner != paper_id:
        raise InvalidRequest("这个 PDF 已属于另一篇论文，请核对文件")
    current = ctx.store.papers.get_fulltext(paper_id)
    if current and current.pdf_sha256 and current.pdf_sha256 != sha256:
        raise InvalidRequest("这篇论文已经有另一份 PDF，请刷新后查看")
    if metadata.conflicting_identifiers:
        raise InvalidRequest("PDF 中的标识符互相冲突，请核对文件")
    found = metadata.identifier
    if found and found.kind != "url":
        alias = Alias(found.kind, found.value)
        known = {a for a in ctx.store.papers.aliases_of(paper_id) if a.scheme == alias.scheme}
        owners = ctx.store.papers.find_ids_by_aliases((alias,))
        if (known and alias not in known) or owners.difference({paper_id}):
            raise InvalidRequest(f"PDF 的标识符 {found.value} 与这篇论文不符，请核对文件")


def _attach_pdf(
    ctx: AppContext,
    paper_id: str,
    file_name: str,
    content: bytes,
    sha256: str,
    *,
    metadata: PdfMetadata,
    from_browser: bool = False,
) -> InboxItem:
    with ctx.store.atomic():
        _check_target(ctx, paper_id, sha256, metadata)
        if existing := ctx.store.inbox.completed_pdf(paper_id, sha256):
            current = ctx.store.papers.get_fulltext(paper_id)
            if current and current.pdf_sha256 == sha256:
                return existing
        if from_browser:
            _store_pdf(
                ctx, paper_id, content, sha256, provider="browser", license_basis="subscribed"
            )
        else:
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


def _check_browser_pdf(metadata: PdfMetadata, claimed: Identified, title: str) -> None:
    if metadata.conflicting_identifiers:
        raise InvalidRequest("PDF 中的标识符互相冲突，请确认后手动添加")
    if metadata.identifier is not None:
        if metadata.identifier != claimed:
            raise InvalidRequest(f"PDF 中的标识符 {metadata.identifier.value} 与论文 DOI 不符")
        return
    expected = title_key(title)
    if sum(2 if ord(ch) > 127 else 1 for ch in expected) < MIN_TITLE_KEY:
        raise InvalidRequest("PDF 中没有 DOI，论文标题太短，无法可靠核对，请确认后手动添加")
    if expected not in title_key(unwrap_line_hyphens(metadata.first_page)):
        raise InvalidRequest("PDF 中没有 DOI，首页也找不到论文标题，请确认后手动添加")


def verify_browser_pdf(ctx: AppContext, paper_id: str, doi: str, content: bytes) -> PdfMetadata:
    _check_pdf(content)
    normalized = normalize_doi(doi)
    if normalized is None:
        raise InvalidRequest("浏览器没有识别到论文 DOI")
    claimed = Identified("doi", normalized)
    target = ctx.store.papers.get(paper_id)
    if target is None:
        raise NotFound("没有找到要补 PDF 的论文")
    if Alias("doi", claimed.value) not in ctx.store.papers.aliases_of(paper_id):
        raise InvalidRequest("浏览器页面的 DOI 与选中的论文不符")
    metadata = ctx.documents.paper_metadata(content) if ctx.documents else PdfMetadata()
    _check_browser_pdf(metadata, claimed, target.title)
    _check_target(ctx, paper_id, hashlib.sha256(content).hexdigest(), metadata)
    return metadata


def add_browser_pdf(ctx: AppContext, paper_id: str, doi: str, content: bytes) -> InboxItem:
    metadata = verify_browser_pdf(ctx, paper_id, doi, content)
    return _attach_pdf(
        ctx,
        paper_id,
        f"{(normalize_doi(doi) or doi).replace('/', '_')}.pdf",
        content,
        hashlib.sha256(content).hexdigest(),
        metadata=metadata,
        from_browser=True,
    )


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
    metadata = ctx.documents.paper_metadata(content) if ctx.documents else PdfMetadata()
    if metadata.identifier is None and not metadata.conflicting_identifiers and identifier:
        hint = identify(identifier)
        if hint is not None and hint.kind != "url":
            metadata = replace(metadata, identifier=hint)
    if paper_id is not None:
        return _attach_pdf(ctx, paper_id, file_name, content, sha256, metadata=metadata)
    existing = ctx.store.papers.paper_with_pdf(sha256)
    if existing is not None and (previous := ctx.store.inbox.completed_pdf(existing, sha256)):
        return previous
    item = _record(ctx, "pdf", file_name[:255], sha256)
    if existing is not None:
        return _finish(ctx, item, existing, None)
    paper_id, note = _paper_for_pdf(ctx, metadata, item)
    now = ctx.now_iso()
    with ctx.store.atomic():
        same_file = ctx.store.papers.paper_with_pdf(sha256)
        if same_file is not None:
            previous = ctx.store.inbox.completed_pdf(same_file, sha256)
            return _finish(ctx, item, same_file, previous.error if previous else None)
        if paper_id is None:
            record = SourceRecord(
                title=metadata.title or _title_from_file(file_name), authors=metadata.authors
            )
            paper_id = resolve_record(ctx.store.papers, record, now, match_title=False)
        _store_pdf(ctx, paper_id, content, sha256)
        return _finish(ctx, item, paper_id, note)
