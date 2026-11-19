"""把主题关键词翻译成各家检索语法，或者在本地过滤不支持布尔检索的结果。"""

import unicodedata
from collections.abc import Callable

from litgleaner.domain.query import HistoricalSearch, KeywordSearch


def _quoted(term: str) -> str:
    return '"' + term.replace('"', " ").strip() + '"'


def boolean_query(
    query: KeywordSearch,
    *,
    phrase: Callable[[str], str] = _quoted,
    or_op: str = "OR",
    and_op: str = "AND",
    not_op: str = "NOT",
) -> str:
    """组内任一、组间全部；phrase 决定每个词的字段和引用写法。"""
    groups = ((query.terms,) if query.terms else ()) + query.required
    text = f" {and_op} ".join(
        "(" + f" {or_op} ".join(phrase(term) for term in group) + ")" for group in groups
    )
    if query.exclude:
        excluded = f" {or_op} ".join(phrase(term) for term in query.exclude)
        text += f" {not_op} ({excluded})"
    return text


def _fold(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def matches_terms(
    query: HistoricalSearch | KeywordSearch, title: str, abstract: str | None
) -> bool:
    """按全部必需组和排除词过滤不支持布尔检索的 API 结果。"""
    haystack = _fold(f"{title} {abstract or ''}")
    if any(_fold(term) in haystack for term in query.exclude):
        return False
    groups = ((query.terms,) if query.terms else ()) + query.required
    return all(any(_fold(term) in haystack for term in group) for group in groups)
