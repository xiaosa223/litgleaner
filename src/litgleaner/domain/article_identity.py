"""Identity checks for text from the opening pages of an article."""

import re
from collections.abc import Sequence

from litgleaner.domain.identity import (
    MIN_TITLE_KEY_LENGTH,
    normalize_doi,
    title_key,
    unwrap_line_hyphens,
)

NON_ARTICLE_PDF_MARKERS = (
    "supplementary material for",
    "electronic supporting information",
    "supplementary information for",
    "supporting information for",
    "moesm",
    "plain language summary",
)
_REFERENCES = re.compile(r"(?im)^\s*(?:\d+\.?\s+)?(?:references|bibliography|works cited)\s*$")
_DOI = re.compile(r"(?i)\b10\.\d{1,9}/[^\s<>\"“”]+")
_CITATION = re.compile(r"(?i)^\s*(?:\[\d+\]|\d+[.)]\s+|(?:cite|citation for|see also)\b)")


def matches_article(pages: Sequence[str], doi: str, title: str) -> bool:
    if not pages:
        return False
    text = unwrap_line_hyphens("\n".join(pages[:3]))
    opening = " ".join(text[:5000].casefold().split())
    if any(marker in opening for marker in NON_ARTICLE_PDF_MARKERS):
        return False
    article = _REFERENCES.split(text, maxsplit=1)[0]
    expected_title = title_key(title)
    if expected_title and _has_title(article[:5000], expected_title):
        return True
    expected_doi = normalize_doi(doi)
    for line in article.splitlines():
        if _CITATION.match(line):
            continue
        if match := _DOI.search(line):
            found = match.group().casefold()
            return expected_doi in (found, found.rstrip(".,;:)]}"))
    return False


def _has_title(text: str, expected: str) -> bool:
    if len(expected) >= MIN_TITLE_KEY_LENGTH:
        return expected in title_key(text)
    return any(title_key(line) == expected for line in text.splitlines())
