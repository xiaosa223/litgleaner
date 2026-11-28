import re
import unicodedata
from collections.abc import Iterable, Mapping
from itertools import islice

from litgleaner.application.context import AppContext
from litgleaner.domain.chunker import ChunkedDocument
from litgleaner.domain.concept_hygiene import is_noise_concept_name
from litgleaner.domain.guidance import AnswerCard
from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.memory import MemoryPaper
from litgleaner.domain.paper_mention import MentionSource, PaperMention, PaperMentionView
from litgleaner.domain.reading_memory import UserNoteExcerpt, note_excerpts

_MAX_SCAN_CHARS = 1_000_000
_ACRONYM = re.compile(r"(?<![\w-])[A-Za-z0-9][A-Za-z0-9-]{3,31}(?![\w-])", re.ASCII)
_GENERIC_ACRONYMS = frozenset({"COVID-19", "ACM-DL", "HTTPS", "SOTA", "LLMS"})
_GENERIC_TITLES = frozenset(
    {"a survey", "an overview", "a review", "systematic review", "a study", "experiment setup"}
)


def _normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).split())


def _acronyms(text: str) -> set[str]:
    terms: set[str] = set()
    for term in _ACRONYM.findall(_normalize(text)):
        if (
            term.upper() not in _GENERIC_ACRONYMS
            and not is_noise_concept_name(term)
            and sum(char.isupper() or char.isdigit() for char in term) >= 2
        ):
            terms.add(term.casefold())
    return terms


def _title_terms(title: str) -> set[str]:
    title = _normalize(title)
    terms = _acronyms(title)
    short = title.partition(":")[0].strip()
    if (
        5 <= len(short) <= 160
        and not is_noise_concept_name(short)
        and short.casefold() not in _GENERIC_TITLES
    ):
        terms.add(short.casefold())
    return terms


def _target_terms(
    papers: Mapping[str, MemoryPaper], source_id: str, methods: Mapping[str, tuple[str, ...]]
) -> dict[str, str]:
    candidates: dict[str, set[str]] = {}
    for paper_id, paper in papers.items():
        terms = _title_terms(paper.title)
        for name in methods.get(paper_id, ()):
            if not is_noise_concept_name(name):
                terms.update(_acronyms(name))
        for term in terms:
            candidates.setdefault(term, set()).add(paper_id)
    return {
        term: next(iter(ids))
        for term, ids in candidates.items()
        if len(ids) == 1 and source_id not in ids
    }


def _pattern(terms: Iterable[str]) -> re.Pattern[str]:
    ordered = sorted(terms, key=lambda term: (-len(term), term))
    alternatives = "|".join(re.escape(term) for term in ordered)
    return re.compile(rf"(?<![a-z0-9_])(?:{alternatives})(?![a-z0-9_])", re.IGNORECASE)


def _matches(
    pieces: Iterable[tuple[int | None, str]], terms: Mapping[str, str]
) -> Iterable[tuple[int | None, str, str, str]]:
    if not terms:
        return
    pattern = _pattern(terms)
    seen: set[tuple[int | None, str]] = set()
    remaining = _MAX_SCAN_CHARS
    for page, raw in pieces:
        text = _normalize(raw[:remaining])
        remaining -= min(remaining, len(raw))
        for match in pattern.finditer(text):
            term = match[0]
            target = terms.get(term.casefold())
            if target is None or (page, target) in seen:
                continue
            seen.add((page, target))
            yield page, target, term, text[max(0, match.start() - 45) : match.end() + 85].strip()
        if remaining <= 0:
            return


def index(
    ctx: AppContext,
    source: MentionSource,
    pieces: Iterable[tuple[int | None, str]],
    *,
    limit: int = 16,
) -> None:
    terms = _target_terms(
        ctx.store.mentions.library(), source.paper_id, ctx.store.mentions.method_names()
    )
    now = ctx.now_iso()
    rows = tuple(
        PaperMention(
            stable_hash((source.kind, source.id, source.paper_id, target, page)),
            source,
            target,
            page,
            term,
            snippet,
            now,
        )
        for page, target, term, snippet in islice(_matches(pieces, terms), limit)
    )
    ctx.store.mentions.replace(source, rows)


def index_body(ctx: AppContext, paper_id: str, document: ChunkedDocument) -> None:
    index(
        ctx,
        MentionSource("paper_body", paper_id, paper_id),
        (
            (chunk.page_start if chunk.page_start == chunk.page_end else None, chunk.text)
            for chunk in document.chunks
        ),
        limit=64,
    )


def save_card(ctx: AppContext, card: AnswerCard) -> AnswerCard:
    with ctx.store.atomic():
        saved = ctx.store.learning.add_card(card)
        index(ctx, MentionSource("answer_card", saved.id, saved.paper_id), ((None, saved.text),))
        return saved


def latest_note_excerpt(ctx: AppContext, paper_id: str) -> str | None:
    note = note_excerpts(ctx.store.reader.annotations(paper_id)).get(paper_id)
    return note.text if note else None


def views(
    ctx: AppContext,
    paper_id: str,
    *,
    papers: Mapping[str, MemoryPaper] | None = None,
    notes: Mapping[str, UserNoteExcerpt] | None = None,
) -> tuple[PaperMentionView, ...]:
    rows = ctx.store.mentions.for_paper(paper_id, 50)
    if not rows:
        return ()
    papers = (
        papers
        if papers is not None
        else ctx.store.mentions.library(
            {pid for row in rows for pid in (row.source.paper_id, row.target_paper_id)}
        )
    )
    if notes is None:
        notes = note_excerpts(
            ctx.store.mentions.annotations({row.target_paper_id for row in rows} & papers.keys())
        )
    excerpts = {key: note.text for key, note in notes.items()}
    return tuple(
        PaperMentionView(
            row.id,
            row.source.kind,
            row.source.paper_id,
            papers[row.source.paper_id].title,
            row.target_paper_id,
            papers[row.target_paper_id].title,
            row.page,
            row.matched_term,
            row.snippet,
            papers[row.target_paper_id].reading_status,
            excerpts.get(row.target_paper_id),
        )
        for row in rows
        if row.source.paper_id in papers and row.target_paper_id in papers
    )
