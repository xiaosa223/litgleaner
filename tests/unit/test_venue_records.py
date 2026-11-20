import pytest
from pydantic import ValidationError

from litgleaner.domain.venues import (
    OpenVenueRecord,
    VenueEntry,
    VenueMetric,
    is_preprint,
    normalize_issn,
    publication,
)


def record(**changes):
    return OpenVenueRecord.model_validate(
        {
            "issn_l": "0028-0836",
            "issns": ["14764687", "0028-0836", "bogus"],
            "display_name": "Nature",
            "publisher": "Nature Portfolio",
            "is_in_doaj": False,
            "is_core": True,
            "h_index": 1981,
            "two_year_mean_citedness": 21.53,
            "source": "Directory",
            "fetched_at": "2026-11-20T00:00:00+00:00",
            **changes,
        }
    )


def test_record_normalizes_issns_and_keeps_linking_issn_first():
    item = record()
    assert item.issns == ("0028-0836", "1476-4687")
    assert normalize_issn("14764687") == "1476-4687"


@pytest.mark.parametrize(
    "changes",
    [{"issn_l": "1234-5678"}, {"source": ""}, {"h_index": -1}, {"two_year_mean_citedness": -1}],
)
def test_record_rejects_invalid_values(changes):
    with pytest.raises(ValidationError):
        record(**changes)


def test_publication_keeps_user_metrics_and_adds_open_record():
    metric = VenueMetric(system="JCR", year=2025, source="Institution", tier="Q1")
    entry = VenueEntry(name="Nature", issn="0028-0836", tier="Q1", metrics=(metric,))
    merged = publication(entry, record())
    assert merged is not None
    assert merged.metrics == (metric,) and merged.tier == "Q1"
    assert merged.open == record()
    assert publication(entry, None).open is None


def test_publication_from_open_record_alone_uses_its_name_and_linking_issn():
    merged = publication(None, record())
    assert merged is not None
    assert (merged.name, merged.issn, merged.tier, merged.metrics) == (
        "Nature",
        "0028-0836",
        None,
        (),
    )
    assert publication(None, None) is None


@pytest.mark.parametrize(
    ("types", "issn", "matched", "alias", "expected"),
    [
        (("Posted-Content",), "0028-0836", True, False, True),
        ((), None, False, True, True),
        ((), "0028-0836", False, True, False),
        ((), None, True, True, False),
        (("journal-article",), None, False, False, False),
    ],
)
def test_preprint_rule(types, issn, matched, alias, expected):
    assert is_preprint(types, issn, matched=matched, has_preprint_alias=alias) is expected
