"""通用学术 RSS/Atom 订阅来源。"""

from datetime import date
from xml.sax.saxutils import escape

import pytest
from tests.helpers.http import Router

from litgleaner.adapters.sources.rss import RssSource
from litgleaner.domain.errors import ConfigError, SchemaChanged
from litgleaner.domain.query import JournalWatch, KeywordSearch

ATOM = b"""<?xml version="1.0"?>
<feed xmlns="http://www.w3.org/2005/Atom">
 <entry><title>Graph Learning for EEG</title><summary>Robust EEG graph model.</summary>
  <published>2026-11-04T12:00:00Z</published><id>https://doi.org/10.1109/demo.1</id>
  <author><name>Ada Lovelace</name></author><link href="https://example.org/paper"/>
 </entry>
 <entry><title>Old EEG paper</title><published>2026-09-01</published></entry>
</feed>"""
RSS = b"""<rss version="2.0"><channel><item><title>EEG alert</title>
<description>New work on EEG.</description><pubDate>Wed, 04 Nov 2026 12:00:00 GMT</pubDate>
<link>https://example.org/rss-paper</link><author>Grace Hopper</author></item></channel></rss>"""


def source(router: Router, **options) -> RssSource:
    defaults = {
        "feeds": [
            {
                "url": "https://feeds.example.org/atom",
                "venue": "IEEE Example",
                "issns": ["1234-5678"],
            }
        ],
        "min_interval_seconds": 0,
    }
    defaults.update(options)
    return RssSource(
        "academic_rss",
        defaults,
        contact_email="contact@example.org",
        transport=router.transport,
        today=lambda: date(2026, 11, 5),
    )


def test_atom_parses_metadata_and_filters_by_window_and_query():
    router = Router().reply("feeds.example.org/atom", body=ATOM)
    result = source(router).fetch(KeywordSearch(terms=("EEG",)), None)
    assert len(result.records) == 1
    record = result.records[0]
    assert (record.title, record.abstract, record.authors) == (
        "Graph Learning for EEG",
        "Robust EEG graph model.",
        ("Ada Lovelace",),
    )
    assert record.venue == "IEEE Example"
    assert record.issn == "1234-5678"
    assert record.doi == "10.1109/demo.1"
    assert record.external_ids == {"url": "https://example.org/paper"}
    assert result.next_cursor == "2026-11-05"
    assert result.raw and b"Graph Learning" in result.raw


def test_rss_supports_journal_issn_selection_and_rfc_date():
    router = Router().reply("feeds.example.org/atom", body=RSS)
    result = source(
        router,
        feeds=[
            {"url": "https://feeds.example.org/atom", "venue": "EI Journal", "issns": ["1111-2222"]}
        ],
    ).fetch(JournalWatch(issns=("1111-2222",)), None)
    assert len(result.records) == 1
    assert result.records[0].published_at == date(2026, 11, 4)
    assert result.records[0].authors == ("Grace Hopper",)
    assert result.records[0].external_ids == {"url": "https://example.org/rss-paper"}


def test_journal_watch_skips_feeds_without_matching_issn():
    router = Router()
    result = source(
        router,
        feeds=[{"url": "https://feeds.example.org/atom", "issns": ["1111-2222"]}],
    ).fetch(JournalWatch(issns=("3333-4444",)), None)
    assert result.records == ()
    assert router.requests == []


def test_keyword_exclusions_are_applied_after_feed_query():
    result = source(Router().reply("feeds.example.org/atom", body=ATOM)).fetch(
        KeywordSearch(terms=("EEG",), exclude=("robust",)), None
    )
    assert result.records == ()


def test_invalid_feed_configuration_and_xml_are_reported():
    with pytest.raises(ConfigError, match="academic_rss"):
        source(Router(), feeds=[])
    with pytest.raises(SchemaChanged, match="合法 XML"):
        source(Router().reply("feeds.example.org/atom", body=b"<feed")).fetch(
            KeywordSearch(terms=("EEG",)), None
        )


def test_limit_preserves_cursor_and_never_returns_extra_records():
    body = RSS.replace(
        b"</channel>",
        b"<item><title>Another EEG paper</title><pubDate>2026-11-04</pubDate></item></channel>",
    )
    result = source(Router().reply("feeds.example.org/atom", body=body), max_records=1).fetch(
        KeywordSearch(terms=("EEG",)), "2026-11-03"
    )
    assert len(result.records) == 1
    assert result.truncated and result.next_cursor == "2026-11-03"


def test_nonmatching_entries_do_not_consume_result_limit():
    body = RSS.replace(
        b"<channel>",
        b"<channel><item><title>Unrelated paper</title><pubDate>2026-11-04</pubDate></item>",
    )
    result = source(Router().reply("feeds.example.org/atom", body=body), max_records=1).fetch(
        KeywordSearch(terms=("EEG",)), None
    )
    assert len(result.records) == 1
    assert not result.truncated and result.next_cursor == "2026-11-05"


def test_atom_xhtml_fields_and_nested_source_are_mapped_correctly():
    body = b"""<feed xmlns="http://www.w3.org/2005/Atom"><entry>
      <source><title>Feed title</title><updated>2020-01-01</updated></source>
      <title type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"
        >EEG <b>learning</b></div></title>
      <summary type="xhtml"><div xmlns="http://www.w3.org/1999/xhtml"
        >Graph <b>models</b>.</div></summary>
      <published>2026-11-04</published>
    </entry></feed>"""
    result = source(Router().reply("feeds.example.org/atom", body=body)).fetch(
        KeywordSearch(terms=("EEG",)), None
    )
    assert len(result.records) == 1
    assert result.records[0].title == "EEG learning"
    assert result.records[0].abstract == "Graph models."


def test_article_identifiers_exclude_references_in_prose():
    body = ATOM.replace(b"Robust EEG graph model.", b"Builds on 10.1109/reference.2.")
    result = source(Router().reply("feeds.example.org/atom", body=body)).fetch(
        KeywordSearch(terms=("EEG",)), None
    )
    assert result.records[0].doi == "10.1109/demo.1"


@pytest.mark.parametrize(
    "doi",
    [
        "10.1000/example(1)",
        "10.1002/(SICI)1097-0258(19970630)16:12<1391::AID-SIM553>3.0.CO;2-I",
    ],
)
@pytest.mark.parametrize("field", ["doi", "guid", "link"])
def test_structured_doi_preserves_legal_punctuation(doi: str, field: str):
    value = f"https://doi.org/{doi}" if field == "link" else doi
    body = RSS.replace(b"</item>", f"<{field}>{escape(value)}</{field}></item>".encode())
    result = source(Router().reply("feeds.example.org/atom", body=body)).fetch(
        KeywordSearch(terms=("EEG",)), None
    )
    assert result.records[0].doi == doi.lower()


def test_keyword_filter_uses_shared_normalization():
    body = RSS.replace(b"EEG alert", "ＥＥＧ graph   learning".encode()).replace(
        b"New work on EEG.", b"Graph models."
    )
    result = source(Router().reply("feeds.example.org/atom", body=body)).fetch(
        KeywordSearch(terms=("EEG",), required=(("graph learning",),)), None
    )
    assert len(result.records) == 1


def test_feed_xml_encoding_declaration_is_respected():
    body = (
        '<?xml version="1.0" encoding="utf-16"?><rss><channel><item>'
        "<title>脑电学习 EEG</title><pubDate>2026-11-04</pubDate>"
        "</item></channel></rss>"
    ).encode("utf-16")
    result = source(Router().reply("feeds.example.org/atom", body=body)).fetch(
        KeywordSearch(terms=("脑电",)), None
    )
    assert len(result.records) == 1
    assert result.records[0].title == "脑电学习 EEG"
