from litgleaner.application.paper_mentions import _matches, _target_terms
from litgleaner.domain.memory import MemoryPaper


def test_distinctive_title_and_method_acronyms_use_whole_terms_and_global_ambiguity():
    papers = {
        "source": MemoryPaper("source", "Shared Method: First", "reading"),
        "target": MemoryPaper("target", "Shared Method: Second", "read"),
        "unique": MemoryPaper("unique", "A Survey: Reusable Methods", "read"),
        "long": MemoryPaper(
            "long", "BERT: An Investigation Into Many Different Sequence Tasks", "queued"
        ),
    }
    terms = _target_terms(
        papers, "source", {"unique": ("LIME", "BASELINE", "abcD", "3DGS", "1234")}
    )
    assert "shared method" not in terms
    assert "a survey" not in terms and "baseline" not in terms and "abcd" not in terms
    assert terms["lime"] == "unique" and terms["bert"] == "long"
    assert terms["3dgs"] == "unique" and "1234" not in terms
    assert list(_matches(((0, "LIMES and BERTS do not match."),), terms)) == []
    matches = tuple(_matches(((1, "Use ＬＩＭＥ and BERT, then LIME again."),), terms))
    assert [(page, target, term) for page, target, term, _ in matches] == [
        (1, "unique", "LIME"),
        (1, "long", "BERT"),
    ]


def test_duplicate_method_acronyms_are_not_assigned_to_an_arbitrary_paper():
    papers = {key: MemoryPaper(key, title, "read") for key, title in (("a", "One"), ("b", "Two"))}
    assert _target_terms(papers, "a", {"a": ("SHAP",), "b": ("SHAP",)}) == {}


def test_mention_scan_is_bounded_by_total_normalized_input():
    text = "plain " * 170_000 + " UNIQUE"
    assert tuple(_matches(((2, text), (3, "UNIQUE")), {"unique": "target"})) == ()
