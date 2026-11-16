from litgleaner.domain.review_prompt import (
    PastAnswer,
    ReviewMaterials,
    SourcePage,
    choose_prompt,
    mask_term,
)

_RIGHT = PastAnswer("k1", "P1", "它为什么有效？", "用局部线性模型近似。", "correct", "correct")
_WRONG = PastAnswer("k2", "P1", "它和 SHAP 有何不同？", "完全一样。", "misunderstood", "incorrect")
_DEF = SourcePage("P1", 3, "LIME explains a prediction by fitting a local surrogate model.")
_PLAIN = SourcePage("P2", 5, "A surrogate is fitted around the instance.")


def _materials(**changes: object) -> ReviewMaterials:
    base = ReviewMaterials(
        names=("LIME", "Local Interpretable Model-agnostic Explanations"),
        answers=(),
        definitions=(),
        guide_text=None,
        source=SourcePage("P1", 2, None),
    )
    return ReviewMaterials(**{**base.__dict__, **changes})


def test_mask_term_hides_every_name_case_insensitively() -> None:
    masked = mask_term("Lime is here; LIME again.", ("LIME",))
    assert masked == "____ is here; ____ again."
    assert mask_term("no term", ("LIME",)) is None
    assert mask_term("a b c", ("a",)) is None


def test_explain_only_without_material_points_to_source() -> None:
    prompt = choose_prompt(_materials(), reviews=0)
    assert prompt.form == "explain"
    assert prompt.reference == "source"
    assert prompt.source == SourcePage("P1", 2, None)


def test_forms_rotate_by_review_count() -> None:
    materials = _materials(answers=(_RIGHT,), definitions=(_DEF,))
    forms = [choose_prompt(materials, reviews=n).form for n in range(4)]
    assert forms == ["reanswer", "explain", "recognize", "reanswer"]


def test_reanswer_uses_the_question_and_marks_misunderstanding() -> None:
    prompt = choose_prompt(_materials(answers=(_WRONG,)), reviews=0)
    assert prompt.form == "reanswer"
    assert prompt.prompt == _WRONG.question
    assert prompt.answers == (_WRONG,)
    assert prompt.reference == "user"


def test_explain_reference_priority() -> None:
    with_right = choose_prompt(_materials(answers=(_WRONG, _RIGHT), definitions=(_DEF,)), 1)
    assert (with_right.form, with_right.reference, with_right.answers) == (
        "explain",
        "user",
        (_RIGHT,),
    )
    author = choose_prompt(_materials(answers=(_WRONG,), definitions=(_PLAIN,)), 1)
    assert (author.form, author.reference, author.definition) == ("explain", "author", _PLAIN)
    model = choose_prompt(_materials(guide_text="模型讲解"), 0)
    assert (model.reference, model.model_text) == ("model", "模型讲解")


def test_recognize_needs_definition_containing_term() -> None:
    plain = _materials(definitions=(_PLAIN,))
    assert [choose_prompt(plain, n).form for n in range(2)] == ["explain", "explain"]
    prompt = choose_prompt(_materials(definitions=(_PLAIN, _DEF)), reviews=1)
    assert prompt.form == "recognize"
    assert prompt.prompt == "____ explains a prediction by fitting a local surrogate model."
    assert prompt.definition == _DEF
    assert prompt.source == SourcePage("P1", 3, None)


def test_mask_term_respects_word_boundaries_for_ascii_terms() -> None:
    assert mask_term("An SVM baseline.", ("VM",)) is None
    assert mask_term("EEGNet decodes EEG signals.", ("EEG",)) == "EEGNet decodes ____ signals."
    assert mask_term("ACS-ATCN, a model.", ("ACS-ATCN",)) == "____, a model."
    assert mask_term("基于注意力机制的模型", ("注意力",)) == "基于____机制的模型"


def test_recognize_falls_back_when_term_only_appears_inside_other_words() -> None:
    inner = SourcePage("P3", 1, "SVM is a classifier with margins.")
    materials = _materials(names=("VM",), definitions=(inner,))
    assert [choose_prompt(materials, n).form for n in range(2)] == ["explain", "explain"]
