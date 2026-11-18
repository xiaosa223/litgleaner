from pathlib import Path

import pytest
from pydantic import ValidationError

from litgleaner.domain.errors import InvalidRequest
from litgleaner.domain.rubric import BibliometricsConfig, Rubric, compute_score
from litgleaner.domain.rubric_presets import RUBRIC_PRESETS
from litgleaner.domain.venues import VenueCatalog, merge_entries, parse_venue_csv

DEFAULT = Path(__file__).parents[2] / "config/rubrics/default.json"


def test_legacy_hashes_and_prompt_schema():
    legacy = Rubric.model_validate_json(DEFAULT.read_text())
    rubric = Rubric.model_validate(
        {**legacy.model_dump(), "schema_version": 2, "bibliometrics": {}}
    )
    assert RUBRIC_PRESETS[0].rubric == legacy
    assert rubric.bibliometrics == BibliometricsConfig()
    assert rubric.semantic_hash == legacy.semantic_hash == "2f7adddb75f76f96"
    assert rubric.policy_hash == rubric.effective_policy_hash("catalog") == "91225fcd5c395d0a"
    assert rubric.assessment_schema() == legacy.assessment_schema()
    assert "exclusions" not in legacy.assessment_schema()["properties"]


def test_v2_hash_separation_and_weight_validation():
    legacy = Rubric.model_validate_json(DEFAULT.read_text())
    body = legacy.model_dump()
    rule = {"key": "bad", "label": "Bad", "condition": "Only bad papers"}
    rubric = Rubric.model_validate({**body, "exclusions": [rule]})
    labeled = Rubric.model_validate({**body, "exclusions": [{**rule, "label": "Rename"}]})
    assert rubric.semantic_hash != legacy.semantic_hash
    assert (
        labeled.semantic_hash == rubric.semantic_hash and rubric.policy_hash == legacy.policy_hash
    )
    with pytest.raises(ValidationError, match="不能重复"):
        Rubric.model_validate({**body, "exclusions": [rule, rule]})
    with pytest.raises(ValidationError, match="权重必须大于 0"):
        Rubric.model_validate({**body, "bibliometrics": {"venue_impact": {"enabled": True}}})
    with pytest.raises(ValidationError, match="权重总和必须为 100"):
        Rubric.model_validate(
            {**body, "bibliometrics": {"venue_impact": {"enabled": True, "weight": 10}}}
        )
    citation = Rubric.model_validate(
        {**body, "bibliometrics": {"citation_impact": {"min_citations_after_years": [1, 1]}}}
    )
    venue = Rubric.model_validate(
        {**body, "bibliometrics": {"venue_impact": {"allowed_tiers": ["Q1"]}}}
    )
    assert citation.policy_hash != legacy.policy_hash
    assert citation.effective_policy_hash("a") == citation.effective_policy_hash("b")
    assert venue.effective_policy_hash("a") != venue.effective_policy_hash("b")
    levels = {dim.key: 5 for dim in legacy.dimensions}
    assert compute_score(rubric, levels, fulltext_used=True, triggered_exclusions=("bad",)).gated
    assert compute_score(venue, levels, fulltext_used=True, objective_gated=True).tier == "drop"


def test_catalog_import_normalizes_and_matches_issn_first():
    old = parse_venue_csv(
        '\ufeff期刊,issn,分区,影响因子,aliases\n"Research, Today",01628828,Q2,5,RT | R Today'
    )
    more = parse_venue_csv(
        "会议\t分区\tJIF\taliases\nResearch Today\tQ1\t10\tRT\nAnother\tQ3\t\tAT"
    )
    entries = merge_entries(old, more, "merge")
    catalog = VenueCatalog(entries=entries)
    assert len(entries) == 2
    assert catalog.match("0162-8828", "AT") == catalog.match(None, "Ｒ.Ｔ.") == entries[0]
    assert entries[0].impact_factor == 10 and entries[0].tier == "Q1"
    assert (
        catalog.catalog_hash
        == VenueCatalog.model_validate_json(catalog.model_dump_json()).catalog_hash
    )
    assert merge_entries(old, more[1:], "replace") == more[1:]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "bad\nvalue",
        "venue\n",
        "name,issn\n ,1234-5678",
        "name,jif\nJ,-1",
        "venue,if\nExample,nan",
        'name\n"unterminated',
        "venue\nA,B",
        "name,journal\nA,B",
    ],
)
def test_invalid_import_is_rejected(text):
    with pytest.raises(InvalidRequest):
        parse_venue_csv(text)
