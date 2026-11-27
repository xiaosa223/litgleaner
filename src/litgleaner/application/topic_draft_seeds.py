from collections import Counter
from dataclasses import dataclass, replace

from litgleaner.application.context import AppContext
from litgleaner.domain.identity import Alias, normalize_doi, title_key
from litgleaner.domain.topic import Topic
from litgleaner.domain.venues import normalize_issn
from litgleaner.ports.seed_library import SeedEntry

MAX_SEEDS = 10
ABSTRACT_CHARS = 1500
TITLE_CHARS = 300


@dataclass(frozen=True)
class SuggestedVenue:
    venue: str
    issn: str | None
    count: int
    matched_sets: tuple[str, ...]


def _local_seeds(ctx: AppContext, topic: Topic) -> tuple[list[SeedEntry], tuple[str, ...]]:
    found = []
    missing = []
    for value in topic.seeds.dois:
        doi = normalize_doi(value) or value
        ids = ctx.store.papers.find_ids_by_aliases((Alias("doi", doi),))
        paper = ctx.store.papers.get(next(iter(ids))) if len(ids) == 1 else None
        if paper is None:
            missing.append(value)
        else:
            found.append(
                SeedEntry(paper.title, paper.abstract, doi, venue=paper.venue, issn=paper.issn)
            )
    return found, tuple(missing)


def seeds(ctx: AppContext, topic: Topic) -> tuple[tuple[SeedEntry, ...], tuple[str, ...]]:
    local, missing = _local_seeds(ctx, topic)
    collection = (
        ctx.seed_reader.read_collection(topic.seeds.collection)
        if ctx.seed_reader is not None and topic.seeds.collection
        else ()
    )
    found: list[SeedEntry] = []
    seen: dict[tuple[str, str], int] = {}
    for entry in (*local, *collection):
        doi = normalize_doi(entry.doi)
        key = (
            ("doi", doi)
            if doi
            else (
                ("preprint", entry.preprint_id)
                if entry.preprint_id
                else ("title", title_key(entry.title))
            )
        )
        if not entry.title.strip():
            continue
        if key in seen:
            index = seen[key]
            prior = found[index]
            found[index] = replace(
                prior,
                abstract=prior.abstract or entry.abstract,
                venue=prior.venue or entry.venue,
                issn=prior.issn or entry.issn,
            )
        elif len(found) < MAX_SEEDS:
            seen[key] = len(found)
            found.append(entry)
    supplied = {normalize_doi(entry.doi) for entry in collection}
    return tuple(found), tuple(value for value in missing if normalize_doi(value) not in supplied)


def seed_inputs(entries: tuple[SeedEntry, ...]) -> list[dict[str, str]]:
    return [
        {"title": entry.title[:TITLE_CHARS], "abstract": (entry.abstract or "")[:ABSTRACT_CHARS]}
        for entry in entries
    ]


def suggested_venues(ctx: AppContext, entries: tuple[SeedEntry, ...]) -> tuple[SuggestedVenue, ...]:
    counts: Counter[tuple[str, str | None]] = Counter()
    for seed in entries:
        entry = ctx.venue_catalog.match(seed.issn, seed.venue)
        name = (entry.name if entry else None) or seed.venue
        if name:
            counts[(name, (entry.issn if entry else None) or normalize_issn(seed.issn))] += 1
    return tuple(
        SuggestedVenue(name, issn, count, _matched_sets(ctx, name, issn))
        for (name, issn), count in sorted(
            counts.items(), key=lambda item: (-item[1], item[0][0].casefold(), item[0][1] or "")
        )
    )


def _matched_sets(ctx: AppContext, name: str, issn: str | None) -> tuple[str, ...]:
    entry = ctx.venue_catalog.match(issn, name)
    names = entry.name_keys() if entry else {title_key(name)}
    return tuple(
        sorted(
            key
            for key, values in ctx.journal_sets.items()
            if any(
                title_key(value) in names or (issn is not None and normalize_issn(value) == issn)
                for value in values
            )
        )
    )
