"""用户添加论文时使用的标识符和 PDF 本地书目。"""

import re
from dataclasses import dataclass
from typing import Literal

from litgleaner.domain.identity import normalize_arxiv_id, normalize_doi
from litgleaner.domain.query import IdentifierLookup

Kind = Literal["doi", "arxiv", "url"]
InboxKind = Literal["doi", "arxiv", "url", "pdf"]
InboxStatus = Literal["pending", "done", "failed"]

_DOI = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+)", re.IGNORECASE)
_ARXIV_URL = re.compile(r"arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5}(?:v\d+)?)", re.IGNORECASE)
_ARXIV_ID = re.compile(r"^(?:arxiv:\s*)?(\d{4}\.\d{4,5}(?:v\d+)?)$", re.IGNORECASE)
_ARXIV_STAMP = re.compile(r"arxiv:\s*(\d{4}\.\d{4,5})(?:v\d+)?", re.IGNORECASE)
# arXiv 官方页边戳“arXiv:编号v版本 [分类] 日期”：文字层常排在首页最后，按全页查找
_ARXIV_MARGIN = re.compile(r"arxiv:(\d{4}\.\d{4,5})v\d+\s+\[[a-z][a-z.\-]*\]", re.IGNORECASE)
_URL = re.compile(r"^https?://\S+$", re.IGNORECASE)
# 本文 DOI 常印在首页脚注或页脚，文字层排在前段之后，按全页逐行查找：行尾是带标注的 DOI
# （doi.org 链接、DOI:、IEEE 的 Digital Object Identifier），如 Elsevier 首页底部、MDPI 页脚
# “Sensors 2026, 26, 4045 https://doi.org/…”。参考文献标题之后、[n] 开头的条目不算。
_DOI_LABELLED = re.compile(
    r"(?:(?:^|\b(?:19|20)\d{2}[\d ,.:()\-]{0,40}\s)(?:https?://)?(?:dx\.)?doi\.org/"
    r"|\bdoi(?:\s*:\s*|\s+)|digital object identifier:?\s*)"
    r"[(\[]?(10\.\d{4,9}/\S+)\s*$",
    re.IGNORECASE,
)
_REFERENCES = re.compile(
    r"\s*(?:(?:\d+(?:\.\d+)*|[ivx]+)[.)]?\s+)?(?:references|bibliography|参考文献)\s*$",
    re.IGNORECASE,
)
_CITATION = re.compile(r"\s*\[\d+\]")
FIRST_PAGE_CHARS = 3000  # 首页前段：标题、作者、摘要、页眉页脚里的 DOI 和 arXiv 戳


@dataclass(frozen=True)
class Identified:
    kind: Kind
    value: str


@dataclass(frozen=True)
class PdfMetadata:
    title: str | None = None
    authors: tuple[str, ...] = ()
    identifier: Identified | None = None
    conflicting_identifiers: bool = False
    first_page: str = ""


def _doi(text: str) -> Identified | None:
    found = _DOI.search(text)
    raw = found.group(1).rstrip(".,;:>") if found else ""
    for opening, closing in (("(", ")"), ("[", "]"), ("{", "}")):
        while raw.endswith(closing) and raw.count(closing) > raw.count(opening):
            raw = raw[:-1]
    value = normalize_doi(raw)
    return Identified("doi", value) if value else None


def _arxiv(raw: str) -> Identified | None:
    value = normalize_arxiv_id(raw)
    return Identified("arxiv", value) if value else None


def identify(text: str) -> Identified | None:
    """用户贴进来的一段文字。认不出时返回 None。"""
    stripped = text.strip()
    if not stripped:
        return None
    if doi := _doi(stripped):
        return doi
    found = _ARXIV_URL.search(stripped) or _ARXIV_ID.match(stripped)
    if found:
        return _arxiv(found.group(1))
    return Identified("url", stripped) if _URL.match(stripped) else None


def pdf_identifiers(first_page: str) -> tuple[Identified, ...]:
    """从 PDF 首页识别本文标识符，保留同类冲突供导入路径处理。"""
    lines = []
    for line in first_page.splitlines():
        if _REFERENCES.match(line):
            break
        if not _CITATION.match(line):
            lines.append(line.strip())
    dois = {
        doi
        for line in lines
        if (match := _DOI_LABELLED.search(line) or _DOI.fullmatch(line))
        and (doi := _doi(match.group(1)))
    }
    if dois:
        return tuple(sorted(dois, key=lambda item: item.value))
    text = "\n".join(lines)
    stamp = _ARXIV_MARGIN.search(text) or _ARXIV_STAMP.search(text[:FIRST_PAGE_CHARS])
    arxiv = _arxiv(stamp.group(1)) if stamp else None
    return (arxiv,) if arxiv else ()


@dataclass(frozen=True)
class InboxItem:
    """用户添加的一篇论文：贴进来的标识符或上传的 PDF，以及对上的论文。"""

    id: str
    kind: InboxKind
    value: str  # 标识符、链接或文件名
    status: InboxStatus
    created_at: str
    pdf_sha256: str | None = None
    paper_id: str | None = None
    error: str | None = None


def lookup_query(found: Identified) -> IdentifierLookup:
    """标识符对应的信号源查询。"""
    return IdentifierLookup(
        doi=found.value if found.kind == "doi" else None,
        arxiv_id=found.value if found.kind == "arxiv" else None,
    )


# 给用户看的提示：认得出哪些标识符
ACCEPTED = "DOI（10. 开头）或 arXiv 编号（如 1706.03762）"
