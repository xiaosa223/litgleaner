"""通用 RSS/Atom 学术订阅：来源端负责检索，适配器负责窗口、映射和期刊匹配。"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Mapping
from datetime import date, datetime
from email.utils import parsedate_to_datetime
from typing import Any

import httpx
from pydantic import AnyHttpUrl, Field

from litgleaner.adapters.common.capture import captured_today
from litgleaner.adapters.common.http import HttpClient
from litgleaner.adapters.common.options import SourceOptions, Today, parse_options, utc_today
from litgleaner.adapters.common.query import matches_terms
from litgleaner.adapters.common.records import RecordBuilder, ensure_supported
from litgleaner.adapters.common.text import parse_date, strip_markup
from litgleaner.adapters.common.window import next_cursor, window_from_cursor
from litgleaner.domain.errors import SchemaChanged
from litgleaner.domain.identity import normalize_doi
from litgleaner.domain.query import JournalWatch, KeywordSearch, Query
from litgleaner.ports.source import FetchResult

_ARXIV = re.compile(r"(?:arxiv\.org/(?:abs|pdf)/|10\.48550/arxiv\.)([\w.-]+(?:/\d+)?)", re.I)
_NS = {"atom": "http://www.w3.org/2005/Atom"}
_MAX_FEED_BYTES = 10 * 1024 * 1024


class FeedOptions(SourceOptions):
    url: AnyHttpUrl
    venue: str | None = None
    issns: tuple[str, ...] = ()


class RssOptions(SourceOptions):
    feeds: tuple[FeedOptions, ...] = Field(min_length=1, max_length=100)
    min_interval_seconds: float = Field(default=1.0, ge=0)


class RssSource:
    capabilities: frozenset[type] = frozenset({KeywordSearch, JournalWatch})

    def __init__(
        self,
        name: str,
        options: Mapping[str, Any],
        *,
        contact_email: str | None,
        transport: httpx.BaseTransport | None = None,
        today: Today = utc_today,
    ) -> None:
        self.name = name
        self._options = parse_options(RssOptions, options, name)
        self._today = captured_today(today)
        self._http = HttpClient(
            "学术 RSS",
            contact_email=contact_email,
            min_interval=self._options.min_interval_seconds,
            timeout=self._options.timeout_seconds,
            transport=transport,
        )

    def fetch(self, query: Query, cursor: str | None) -> FetchResult:
        ensure_supported(self.capabilities, query)
        window = window_from_cursor(
            cursor,
            self._today(),
            lookback_days=self._options.lookback_days,
            overlap_days=self._options.overlap_days,
        )
        builder = RecordBuilder(self.name)
        self._http.reset_raw_log()
        matched = 0
        for feed in self._options.feeds:
            if isinstance(query, JournalWatch) and not set(query.issns).intersection(feed.issns):
                continue
            response = self._http.get(str(feed.url))
            if response is None:
                continue
            if len(response.content) > _MAX_FEED_BYTES:
                raise ValueError(f"RSS feed 超过 {_MAX_FEED_BYTES} 字节上限")
            entries = _entries(response.content)
            for entry in entries:
                published = _published(entry)
                if published is None or not window.since <= published <= window.until:
                    continue
                record = _record(entry, feed.venue, feed.issns)
                if isinstance(query, KeywordSearch) and not matches_terms(
                    query, record["title"], record["abstract"]
                ):
                    continue
                matched += 1
                if matched > self._options.max_records:
                    builder.truncate(self._options.max_records)
                    return FetchResult(
                        builder.records,
                        cursor,
                        builder.warnings,
                        raw=self._http.raw_log(),
                        truncated=True,
                    )
                builder.add(**record)
        return FetchResult(
            builder.records,
            next_cursor(window),
            builder.warnings,
            raw=self._http.raw_log(),
        )


def _local_name(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child_text(element: ET.Element, *names: str, strip_tags: bool = True) -> str | None:
    for name in names:
        for child in element:
            if _local_name(child.tag) == name:
                text = "".join(child.itertext())
                value = strip_markup(text) if strip_tags else text.strip()
                if value:
                    return value
    return None


def _entries(text: bytes) -> list[ET.Element]:
    try:
        root = ET.fromstring(text)
    except ET.ParseError as error:
        raise SchemaChanged("RSS 来源返回的不是合法 XML") from error
    kind = _local_name(root.tag)
    if kind == "feed":
        return root.findall("atom:entry", _NS)
    if kind == "rss":
        channel = next((node for node in root if _local_name(node.tag) == "channel"), None)
        if channel is None:
            return []
        return [node for node in channel if _local_name(node.tag) == "item"]
    if kind == "RDF":
        return [node for node in root if _local_name(node.tag) == "item"]
    raise SchemaChanged(f"RSS 来源返回了不支持的 XML 根节点：{kind}")


def _published(entry: ET.Element) -> date | None:
    value = _child_text(entry, "published", "updated", "pubDate", "date")
    if not value:
        return None
    parsed = parse_date(value)
    if parsed:
        return parsed
    try:
        return parsedate_to_datetime(value).date()
    except (TypeError, ValueError, OverflowError):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except ValueError:
            return None


def _record(entry: ET.Element, venue: str | None, issns: tuple[str, ...]) -> dict[str, Any]:
    title = _child_text(entry, "title") or ""
    abstract = _child_text(entry, "description", "summary", "content", "encoded")
    authors = tuple(
        value
        for author in entry
        if _local_name(author.tag) in {"author", "creator"}
        if (value := strip_markup("".join(author.itertext())))
    )
    link_nodes = [
        node
        for node in entry
        if _local_name(node.tag) == "link" and node.attrib.get("rel", "alternate") == "alternate"
    ]
    links = [node.attrib.get("href") or (node.text or "").strip() for node in link_nodes]
    identifier = _child_text(entry, "id", "guid", strip_tags=False) or ""
    identifiers = [
        value
        for value in (_child_text(entry, "doi", strip_tags=False), identifier, *links)
        if value
    ]
    doi = next((value for text in identifiers if (value := normalize_doi(text))), None)
    arxiv = next((match.group(1) for text in identifiers if (match := _ARXIV.search(text))), None)
    return {
        "title": title,
        "abstract": abstract,
        "authors": tuple(dict.fromkeys(authors)),
        "venue": venue or _child_text(entry, "source", "journal"),
        "issn": issns[0] if issns else None,
        "published_at": _published(entry),
        "doi": doi,
        "arxiv_id": arxiv,
        "external_ids": {"url": links[0]} if links else {},
    }
