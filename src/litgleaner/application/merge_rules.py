from collections.abc import Iterable

from litgleaner.application import concept_links
from litgleaner.application.context import AppContext
from litgleaner.domain.concept_keys import RULE_REASONS, rule_candidate_id, rule_pairs
from litgleaner.domain.concept_links import MergeCandidate


def propose(ctx: AppContext, concept_ids: Iterable[str], now: str) -> int:
    wanted = set(concept_ids)
    known = ctx.store.knowledge.every()
    taken = {frozenset((m.concept_a, m.concept_b)) for m in ctx.store.concept_links.merges()}
    mapping = concept_links.canonical(ctx)
    added = 0
    for pair in rule_pairs((c for c in known if c.id in wanted), known):
        if frozenset((pair.drop, pair.keep)) in taken:
            continue
        if mapping.get(pair.drop, pair.drop) == mapping.get(pair.keep, pair.keep):
            continue
        candidate = MergeCandidate(
            rule_candidate_id(pair.drop, pair.keep),
            pair.drop,
            pair.keep,
            RULE_REASONS[pair.kind],
            None,
            now,
            "rule",
        )
        added += ctx.store.concept_links.add_merge(candidate)
    return added
