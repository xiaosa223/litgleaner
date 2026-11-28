"""推送内容。公开卡片是字段白名单：新字段默认不会公开。"""

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

_URL = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_URL_REMOVED = "[链接已移除]"


def strip_urls(text: str | None) -> str | None:
    """模型输出来自不可信的论文内容，里面的链接不能发给任何人。不含链接前缀的裸域名不处理。"""
    return _URL.sub(_URL_REMOVED, text) if text else text


def public_text(text: str) -> str:
    text = re.sub(r"<[^>]*>", "", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = _URL.sub("", text)
    text = re.sub(r"@[\w.-]+", "", text)
    return re.sub(r"(?<!\w)_|_(?!\w)|[*`~]", "", text).strip()


@dataclass(frozen=True)
class MatchedTopic:
    topic_id: str
    name: str


@dataclass(frozen=True)
class DigestGoalLink:
    goal_id: str
    goal_text: str
    reuse: str


@dataclass(frozen=True)
class DigestQuote:
    quote: str
    page: int | None = None


@dataclass(frozen=True)
class ReviewStatement:
    text: str
    paper_ids: tuple[str, ...]


@dataclass(frozen=True)
class ReviewRecall:
    concept_id: str
    name: str
    question: str | None
    answer: str | None = None
    paper_id: str | None = None
    paper_title: str | None = None


@dataclass(frozen=True)
class ReviewDigest:
    pushed_count: int = 0
    read_count: int = 0
    overdue_ids: tuple[str, ...] = ()
    statements: tuple[ReviewStatement, ...] = ()
    recalls: tuple[ReviewRecall, ...] = ()


@dataclass(frozen=True)
class PaperCard:
    paper_id: str
    title: str
    authors: tuple[str, ...]
    venue: str | None
    published_at: str | None
    doi: str | None
    score: int
    tier: str
    provisional: bool
    summary: str | None
    conclusion: str | None
    limitations: tuple[str, ...]
    innovation: str | None
    abstract: str | None
    quotes: tuple[str, ...]
    fulltext_used: bool
    parse_quality: str | None
    tier_label: str = ""
    undetermined: tuple[str, ...] = ()  # 无法判断的维度名称；不在公开白名单里
    upgraded: bool = False  # 之前以临时分推过，读完全文后升级再推一次
    matched_topics: tuple[MatchedTopic, ...] = ()  # 随推送冻结，仅用于私有渠道
    goal_links: tuple[DigestGoalLink, ...] = ()
    sourced_quotes: tuple[DigestQuote, ...] = ()
    fulltext_access: Literal["oa", "campus", "missing"] = "missing"


@dataclass(frozen=True)
class PublicCard:
    title: str
    authors: tuple[str, ...]
    venue: str | None
    published_at: str | None
    doi: str | None
    score: int
    tier: str
    summary: str | None
    conclusion: str | None
    limitations: tuple[str, ...]
    innovation: str | None
    tier_label: str = ""


def to_public_card(card: PaperCard) -> PublicCard:
    return PublicCard(
        title=public_text(card.title),
        authors=tuple(public_text(author) for author in card.authors),
        venue=public_text(card.venue) if card.venue else None,
        published_at=public_text(card.published_at) if card.published_at else None,
        doi=public_text(card.doi) if card.doi else None,
        score=card.score,
        tier=card.tier,
        summary=public_text(card.summary) if card.summary else None,
        conclusion=public_text(card.conclusion) if card.conclusion else None,
        limitations=tuple(public_text(item) for item in card.limitations),
        innovation=public_text(card.innovation) if card.innovation else None,
        tier_label=public_text(card.tier_label),
    )


# 用户对每篇论文做过什么：已加入文献库、已选择但还在写入、不感兴趣。没操作过的不出现。
PaperState = Literal["saved", "queued", "dismissed"]


@dataclass(frozen=True)
class DigestView:
    digest_id: str
    topic_name: str
    period: str
    visibility: str
    cards: tuple[PaperCard | PublicCard, ...]
    states: Mapping[str, PaperState] = field(default_factory=dict)  # 键是 paper_id
    kind: Literal["digest", "review"] = "digest"
    backlog_count: int = 0
    review: ReviewDigest | None = None
