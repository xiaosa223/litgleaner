from litgleaner.domain.knowledge import CONCEPT_KINDS, ConceptOccurrence, concept_kind


def _o(paper: str, kind: str | None, at: str) -> ConceptOccurrence:
    return ConceptOccurrence("c", paper, "core", None, 0, None, False, "h", "v", at, kind)


def test_kind_is_most_common_and_ties_go_to_earliest() -> None:
    items = (
        _o("p3", "dataset", "2026-11-03"),
        _o("p1", "method", "2026-11-01"),
        _o("p2", "dataset", "2026-11-02"),
        _o("p4", "method", "2026-11-04"),
    )
    assert concept_kind(items) == "method"
    assert concept_kind(items[:3]) == "dataset"


def test_kind_ignores_missing_and_is_none_when_all_missing() -> None:
    assert (
        concept_kind((_o("p1", None, "2026-11-01"), _o("p2", "metric", "2026-11-02"))) == "metric"
    )
    assert concept_kind((_o("p1", None, "2026-11-01"),)) is None
    assert concept_kind(()) is None


def test_kinds_are_the_seven_from_adr() -> None:
    assert CONCEPT_KINDS == ("method", "dataset", "metric", "task", "theory", "tool", "other")
