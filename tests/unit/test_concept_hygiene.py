import pytest

from litgleaner.domain.concept_hygiene import deduplicate_paper_concepts, is_noise_concept_name
from litgleaner.domain.concept_status import ReadOccurrence, pending_signal


@pytest.mark.parametrize(
    "name",
    [
        "ABLATION studies",
        "baseline",
        "proposed method (PM)",
        "Experimental Results",
        "evaluation-framework",
        "state-of-the-art",
        "hyperparameters",
        "sensitivity analysis",
        "statistical significance",
        "Related work:",
        "消融实验",
        "实验设置",
        "基线模型",
        "参考文献",
        "（２３）",
        "...",
        "This phrase is far too long to be a concept",
    ],
)
def test_generic_names_are_noise(name):
    assert is_noise_concept_name(name)


@pytest.mark.parametrize(
    "name",
    [
        "递归状态空间模型",
        "H2O",
        "state-space model",
        "Long Short Term Memory Network With Sparse Gating (LSTMSG)",
    ],
)
def test_distinctive_concepts_are_preserved(name):
    assert not is_noise_concept_name(name)


def test_batch_deduplication_combines_aliases_but_keeps_ambiguous_acronyms_separate():
    names = ("Convolutional Network (CNN)", "CNN", "convolutional-networks", "LSTM")
    assert deduplicate_paper_concepts(names) == ((0, 1, 2), (3,))
    assert deduplicate_paper_concepts((*names, "Conditional Neural Noise (CNN)")) == (
        (0, 2),
        (1,),
        (3,),
        (4,),
    )
    assert deduplicate_paper_concepts(("3D Gaussian Splatting (3DGS)", "3DGS")) == ((0, 1),)


def test_pending_signal_requires_distinct_active_papers_or_single_paper_evidence():
    core = ReadOccurrence("concept", "first", "core", "now", "reading", False)
    repeat = ReadOccurrence("concept", "first", "prerequisite", "now", "read", True)
    queued = ReadOccurrence("concept", "second", "core", "now", "queued", True, True)
    mentioned = ReadOccurrence("concept", "second", "mentioned", "now", "read", True)
    assert not pending_signal((core, repeat, queued, mentioned))
    assert pending_signal((core, ReadOccurrence("concept", "second", "prerequisite", "now")))
    assert pending_signal((ReadOccurrence("concept", "first", "core", "now"),))
    assert pending_signal(
        (ReadOccurrence("concept", "second", "mentioned", "now", "reading", False, True),)
    )
