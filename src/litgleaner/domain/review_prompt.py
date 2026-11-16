import re
from dataclasses import dataclass
from typing import Literal

PromptForm = Literal["reanswer", "explain", "recognize"]
ReferenceKind = Literal["user", "author", "model", "source"]
MASK = "____"
_MIN_TERM = 2


@dataclass(frozen=True)
class PastAnswer:
    card_id: str
    paper_id: str
    question: str
    text: str
    verdict: str | None
    overall: str | None


@dataclass(frozen=True)
class SourcePage:
    paper_id: str
    page: int
    quote: str | None


@dataclass(frozen=True)
class ReviewMaterials:
    names: tuple[str, ...]
    answers: tuple[PastAnswer, ...]
    definitions: tuple[SourcePage, ...]
    guide_text: str | None
    source: SourcePage | None


@dataclass(frozen=True)
class ReviewPrompt:
    form: PromptForm
    prompt: str | None
    reference: ReferenceKind
    answers: tuple[PastAnswer, ...] = ()
    definition: SourcePage | None = None
    model_text: str | None = None
    source: SourcePage | None = None


def _ascii_word(char: str) -> bool:
    return char.isascii() and char.isalnum()


def _term_pattern(term: str) -> str:
    before = r"(?<![A-Za-z0-9])" if _ascii_word(term[0]) else ""
    after = r"(?![A-Za-z0-9])" if _ascii_word(term[-1]) else ""
    return before + re.escape(term) + after


def mask_term(text: str, names: tuple[str, ...]) -> str | None:
    terms = sorted({n.strip() for n in names if len(n.strip()) >= _MIN_TERM}, key=len, reverse=True)
    if not terms:
        return None
    pattern = re.compile("|".join(_term_pattern(term) for term in terms), re.IGNORECASE)
    masked = pattern.sub(MASK, text)
    return masked if masked != text else None


def _page(item: SourcePage) -> SourcePage:
    return SourcePage(item.paper_id, item.page, None)


def _recognizable(materials: ReviewMaterials) -> tuple[SourcePage, str] | None:
    for item in materials.definitions:
        masked = mask_term(item.quote or "", materials.names)
        if masked is not None:
            return item, masked
    return None


def _explain(materials: ReviewMaterials) -> ReviewPrompt:
    right = tuple(a for a in materials.answers if a.verdict == "correct")
    if right:
        return ReviewPrompt("explain", None, "user", answers=right, source=materials.source)
    if materials.definitions:
        first = materials.definitions[0]
        return ReviewPrompt("explain", None, "author", definition=first, source=_page(first))
    if materials.guide_text:
        return ReviewPrompt(
            "explain", None, "model", model_text=materials.guide_text, source=materials.source
        )
    return ReviewPrompt("explain", None, "source", source=materials.source)


def choose_prompt(materials: ReviewMaterials, reviews: int) -> ReviewPrompt:
    recognizable = _recognizable(materials)
    forms: list[PromptForm] = ["reanswer"] if materials.answers else []
    forms.append("explain")
    if recognizable is not None:
        forms.append("recognize")
    form = forms[reviews % len(forms)]
    if form == "reanswer":
        answer = materials.answers[(reviews // len(forms)) % len(materials.answers)]
        return ReviewPrompt(
            "reanswer", answer.question, "user", answers=(answer,), source=materials.source
        )
    if form == "recognize" and recognizable is not None:
        definition, masked = recognizable
        return ReviewPrompt(
            "recognize", masked, "author", definition=definition, source=_page(definition)
        )
    return _explain(materials)
