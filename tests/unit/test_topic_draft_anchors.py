from datetime import datetime
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
from tests.unit.test_topic_draft import FIELDS

from litgleaner.application.topic_draft_anchors import resolve_anchor_works
from litgleaner.domain.errors import PermanentError
from litgleaner.domain.paper import SourceRecord
from litgleaner.domain.query import HistoricalSearch, KeywordSearch
from litgleaner.domain.topic_draft import TopicDraft
from litgleaner.ports.source import FetchResult


class Source:
    capabilities = frozenset({HistoricalSearch})

    def __init__(self, records=(), error=None):
        self.records, self.error, self.calls = records, error, []

    def fetch(self, query, cursor):
        self.calls.append((query, cursor))
        if self.error:
            raise self.error
        return FetchResult(tuple(self.records), None)


@pytest.mark.parametrize(
    "dois, expected",
    [
        (("10.1000/A", "10.1000/a"), "10.1000/a"),
        (("10.1000/a", "10.1000/b"), None),
        ((None, None), None),
    ],
)
def test_title_resolution_requires_normalized_exact_titles_and_consistent_dois(dois, expected):
    sources = {
        str(i): Source(
            [
                SourceRecord(title="Original: EEG!", doi=doi),
                SourceRecord(title="Original EEG extension", doi="10.1000/wrong"),
            ]
        )
        for i, doi in enumerate(dois)
    }
    ctx = SimpleNamespace(
        sources=sources,
        clock=lambda: datetime(2026, 1, 1),
        settings=SimpleNamespace(timezone=ZoneInfo("UTC")),
    )
    draft = TopicDraft(
        **FIELDS, include=(), anchor_works=[{"title": "original eeg", "reason": "r"}]
    )
    result = resolve_anchor_works(ctx, draft)
    assert result.anchor_works[0].doi == expected
    for source in sources.values():
        assert len(source.calls) == 1
        assert source.calls[0][0].required == (("original eeg",),)
        assert source.calls[0][0].terms == ()


def test_source_failure_only_adds_one_warning_and_preserves_draft():
    ctx = SimpleNamespace(
        sources={"broken": Source(error=PermanentError("offline"))},
        clock=lambda: datetime(2026, 1, 1),
        settings=SimpleNamespace(timezone=ZoneInfo("UTC")),
    )
    draft = TopicDraft(
        **FIELDS, include=(), anchor_works=[{"title": "Original EEG", "reason": "r"}]
    )
    result = resolve_anchor_works(ctx, draft)
    assert result.anchor_works[0].doi is None
    assert len(result.warnings) == 1


def test_unexpected_source_failure_cannot_fail_drafting_or_expose_error_text():
    ctx = SimpleNamespace(
        sources={"broken": Source(error=RuntimeError("secret detail"))},
        clock=lambda: datetime(2026, 1, 1),
        settings=SimpleNamespace(timezone=ZoneInfo("UTC")),
    )
    draft = TopicDraft(
        **FIELDS, include=(), anchor_works=[{"title": "Original EEG", "reason": "r"}]
    )
    result = resolve_anchor_works(ctx, draft)
    assert len(result.warnings) == 1
    assert "secret detail" not in result.warnings[0]


def test_title_lookup_uses_enabled_sources_with_only_keyword_search():
    source = Source([SourceRecord(title="Original EEG", doi="10.1000/original")])
    source.capabilities = frozenset({KeywordSearch})
    ctx = SimpleNamespace(
        sources={"daily": source},
        clock=lambda: datetime(2026, 1, 1),
        settings=SimpleNamespace(timezone=ZoneInfo("UTC")),
    )
    draft = TopicDraft(
        **FIELDS, include=(), anchor_works=[{"title": "Original EEG", "reason": "r"}]
    )
    result = resolve_anchor_works(ctx, draft)
    assert result.anchor_works[0].doi == "10.1000/original"
    assert len(source.calls) == 1
    assert isinstance(source.calls[0][0], KeywordSearch)
    assert source.calls[0][0].required == (("Original EEG",),)
