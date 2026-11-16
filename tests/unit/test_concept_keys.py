from litgleaner.domain.concept_keys import (
    RulePair,
    abbreviation,
    loose_key,
    rule_candidate_id,
    rule_pairs,
)
from litgleaner.domain.knowledge import Concept


def _c(cid: str, name: str, at: str = "2026-11-01") -> Concept:
    return Concept(cid, name, at)


def test_loose_key_drops_trailing_abbreviation_hyphens_and_plural() -> None:
    assert loose_key("Fault Detection and Isolation (FDI)") == "fault detection and isolation"
    assert loose_key("linear-probe") == loose_key("linear probes") == "linear probe"
    assert loose_key("Gated Recurrent Units") == "gated recurrent unit"
    assert loose_key("process") == "process"
    assert loose_key("analysis") == "analysis"
    assert loose_key("VMs") == "vms"
    assert loose_key("(FDI)") == "(fdi)"


def test_abbreviation_only_for_single_token_in_trailing_parentheses() -> None:
    assert abbreviation("SHapley Additive exPlanations (SHAP)") == "shap"
    assert abbreviation("model (two stage)") is None
    assert abbreviation("SHAP") is None
    assert abbreviation("thing (x)") is None


def test_rule_pairs_spelling_and_abbreviation() -> None:
    old = (
        _c("a", "linear probe", "2026-11-01"),
        _c("b", "SHAP", "2026-11-01"),
        _c("c", "Health Assessment (HA)", "2026-11-01"),
    )
    new = (
        _c("d", "linear-probes", "2026-11-05"),
        _c("e", "SHapley Additive exPlanations (SHAP)", "2026-11-05"),
        _c("f", "Hierarchical Attention (HA)", "2026-11-05"),
        _c("g", "HA", "2026-11-05"),
    )
    pairs = rule_pairs(new, old + new)
    assert set(pairs) == {
        RulePair("d", "a", "spelling"),
        RulePair("b", "e", "abbreviation"),
        RulePair("g", "c", "abbreviation"),
        RulePair("g", "f", "abbreviation"),
    }


def test_rule_pairs_are_unordered_unique_and_skip_self() -> None:
    items = (_c("a", "linear probe"), _c("b", "linear probes", "2026-11-02"))
    assert rule_pairs(items, items) == (RulePair("b", "a", "spelling"),)
    assert rule_pairs((items[0],), (items[0],)) == ()


def test_candidate_id_is_deterministic_and_order_free() -> None:
    assert rule_candidate_id("a", "b") == rule_candidate_id("b", "a")
    assert rule_candidate_id("a", "b").startswith("rule-")
    assert rule_candidate_id("a", "b") != rule_candidate_id("a", "c")


def test_loose_key_keeps_trailing_parentheses_that_are_not_abbreviations() -> None:
    assert loose_key("model (two stage)") == "model (two stage)"
    assert loose_key("1D-CNN (one-dimensional network)") != loose_key("1D CNN")
