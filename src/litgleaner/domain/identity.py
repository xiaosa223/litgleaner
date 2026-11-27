"""论文身份解析与待人工确认的模糊匹配。"""

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from difflib import SequenceMatcher
from itertools import combinations
from typing import Any, Literal

from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.paper import SourceRecord

_DOI_PREFIX = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:)", re.IGNORECASE)
_DOI_BODY = re.compile(r"^10\.\d{1,9}/\S+$")
_ARXIV_PREFIX = re.compile(r"^(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:)", re.IGNORECASE)
_ARXIV_BODY = re.compile(r"^(\d{4}\.\d{4,5}|[a-z\-]+(?:\.[A-Z]{2})?/\d{7})(?:v\d+)?(?:\.pdf)?$")


# “Editorial”“Erratum” 这类短标题到处都有，只靠标题不能判断是同一篇。
MIN_TITLE_KEY_LENGTH = 15
FUZZY_TITLE_THRESHOLD = 0.9
BIBLIOGRAPHIC_SCHEMES = ("doi", "arxiv", "pmid", "pmcid")
MergeDecision = Literal["accepted", "rejected"]
MergeCandidateStatus = Literal["pending", "accepted", "rejected", "undone"]
MergeCandidateReason = Literal[
    "same_title", "fuzzy_title_author", "fuzzy_title_year", "alias_conflict"
]


def normalize_doi(value: str | None) -> str | None:
    if not value:
        return None
    candidate = _DOI_PREFIX.sub("", value.strip()).lower()
    return candidate if _DOI_BODY.match(candidate) else None


def normalize_arxiv_id(value: str | None) -> str | None:
    if not value:
        return None
    match = _ARXIV_BODY.match(_ARXIV_PREFIX.sub("", value.strip()))
    return match.group(1) if match else None


def unwrap_line_hyphens(text: str) -> str:
    return re.sub(r"([A-Za-z0-9])-\s*\r?\n\s*([A-Za-z0-9])", r"\1\2", text)


def title_key(title: str) -> str:
    """大小写、标点、全半角和空白都不影响匹配，非拉丁文字保留。"""
    normalized = unicodedata.normalize("NFKC", title).casefold()
    return "".join(ch for ch in normalized if ch.isalnum())


def _name_parts(author: str) -> tuple[str, ...]:
    """统一成“名 姓”的顺序。“Smith, Alice” 和 “Alice Smith” 是同一个人。"""
    family, comma, given = author.partition(",")
    ordered = f"{given} {family}" if comma else author
    return tuple(clean for part in ordered.split() if (clean := part.strip(".").casefold()))


def _names_match(first: str, second: str) -> bool:
    """姓相同还不够。要求名字能对上，或者首字母一致（A. Smith 和 Alice Smith）。"""
    left, right = _name_parts(first), _name_parts(second)
    if len(left) < 2 or len(right) < 2:
        return False
    if set(left) == set(right):  # 中文姓名常有 “Wei Li” 和 “Li Wei” 两种写法
        return True
    return left[-1] == right[-1] and left[0][0] == right[0][0]


@dataclass(frozen=True)
class Alias:
    scheme: str
    value: str


@dataclass(frozen=True)
class ExistingPaper:
    id: str
    authors: tuple[str, ...]
    title_key: str = ""
    published_at: str | None = None


@dataclass(frozen=True)
class Resolution:
    kind: Literal["new", "existing", "conflict"]
    paper_id: str | None = None
    reason: str | None = None
    conflicting_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class PaperMergeCandidate:
    id: str
    source_paper_id: str
    target_paper_id: str
    reason: MergeCandidateReason
    score: float
    created_at: str
    status: MergeCandidateStatus = "pending"
    decided_at: str | None = None
    detail: dict[str, Any] | None = None


def alias_conflict_candidates(ids: Iterable[str], now: str) -> tuple[PaperMergeCandidate, ...]:
    return tuple(
        PaperMergeCandidate(
            stable_hash([target, source]), source, target, "alias_conflict", 1.0, now
        )
        for target, source in combinations(sorted(set(ids)), 2)
    )


def paper_merge_candidate(
    paper: ExistingPaper, other: ExistingPaper, now: str
) -> PaperMergeCandidate | None:
    if (
        paper.id == other.id
        or min(len(paper.title_key), len(other.title_key)) < MIN_TITLE_KEY_LENGTH
    ):
        return None
    if paper.title_key == other.title_key:
        reason: MergeCandidateReason = "same_title"
        score = 1.0
    else:
        author_matches = bool(
            paper.authors and other.authors and _names_match(paper.authors[0], other.authors[0])
        )
        year_matches = bool(
            paper.published_at
            and other.published_at
            and paper.published_at[:4].isdigit()
            and paper.published_at[:4] == other.published_at[:4]
        )
        if not author_matches and not year_matches:
            return None
        first, second = sorted((paper.title_key, other.title_key))
        matcher = SequenceMatcher(None, first, second, autojunk=False)
        if matcher.quick_ratio() < FUZZY_TITLE_THRESHOLD:
            return None
        score = matcher.ratio()
        if score < FUZZY_TITLE_THRESHOLD:
            return None
        reason = "fuzzy_title_author" if author_matches else "fuzzy_title_year"
    return PaperMergeCandidate(
        stable_hash(sorted((paper.id, other.id))), paper.id, other.id, reason, score, now
    )


def record_aliases(record: SourceRecord) -> tuple[Alias, ...]:
    candidates = (
        ("doi", normalize_doi(record.doi)),
        ("arxiv", normalize_arxiv_id(record.arxiv_id)),
        *sorted(record.external_ids.items()),
    )
    return tuple(Alias(scheme, value) for scheme, value in candidates if value)


def decide_resolution(
    record: SourceRecord,
    alias_hits: frozenset[str],
    title_matches: tuple[ExistingPaper, ...],
) -> Resolution:
    if len(alias_hits) > 1:
        return Resolution("conflict", conflicting_ids=tuple(sorted(alias_hits)))
    if alias_hits:
        return Resolution("existing", paper_id=next(iter(alias_hits)), reason="alias")
    return _resolve_by_title(record, title_matches)


def _resolve_by_title(record: SourceRecord, matches: tuple[ExistingPaper, ...]) -> Resolution:
    if not matches:
        return Resolution("new")
    if record.authors and len(title_key(record.title)) >= MIN_TITLE_KEY_LENGTH:
        for existing in matches:
            if existing.authors and _names_match(record.authors[0], existing.authors[0]):
                return Resolution("existing", paper_id=existing.id, reason="title_author")
    return Resolution("new", conflicting_ids=tuple(sorted(item.id for item in matches)))
