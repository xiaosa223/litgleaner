import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from litgleaner.domain.hashing import stable_hash
from litgleaner.domain.knowledge import Concept, normalize_concept_name

RuleKind = Literal["spelling", "abbreviation"]
RULE_REASONS: dict[RuleKind, str] = {
    "spelling": "写法只差连字符、复数或末尾括号里的缩写",
    "abbreviation": "一个是另一个的缩写",
}
_TRAILING = re.compile(r"\s*\(([^()]+)\)\s*$")
_SEPARATORS = re.compile(r"[\s\-‐‑–—_]+")
_MIN_ABBREVIATION = 2
_MIN_PLURAL = 4
_NOT_PLURAL = ("ss", "us", "is")


@dataclass(frozen=True)
class RulePair:
    drop: str
    keep: str
    kind: RuleKind


def abbreviation(name: str) -> str | None:
    found = _TRAILING.search(normalize_concept_name(name))
    if found is None:
        return None
    short = found[1].strip()
    return short if " " not in short and len(short) >= _MIN_ABBREVIATION else None


def loose_key(name: str) -> str:
    normalized = normalize_concept_name(name)
    base = (_TRAILING.sub("", normalized).strip() if abbreviation(name) else "") or normalized
    words = _SEPARATORS.sub(" ", base).strip().split(" ")
    last = words[-1]
    if len(last) >= _MIN_PLURAL and last.endswith("s") and not last.endswith(_NOT_PLURAL):
        words[-1] = last[:-1]
    return " ".join(words)


def rule_candidate_id(a: str, b: str) -> str:
    return "rule-" + stable_hash(sorted((a, b)))[:24]


def _older(a: Concept, b: Concept) -> tuple[Concept, Concept]:
    return (a, b) if (a.created_at, a.id) <= (b.created_at, b.id) else (b, a)


def _index(known: Iterable[Concept]) -> tuple[dict[str, list[Concept]], ...]:
    keys: dict[str, list[Concept]] = {}
    names: dict[str, list[Concept]] = {}
    shorts: dict[str, list[Concept]] = {}
    for item in known:
        keys.setdefault(loose_key(item.name), []).append(item)
        names.setdefault(normalize_concept_name(item.name), []).append(item)
        short = abbreviation(item.name)
        if short is not None:
            shorts.setdefault(short, []).append(item)
    return keys, names, shorts


def _pairs_for(item: Concept, index: tuple[dict[str, list[Concept]], ...]) -> list[RulePair]:
    keys, names, shorts = index
    found: list[RulePair] = []
    for other in keys.get(loose_key(item.name), ()):
        kept, dropped = _older(item, other)
        found.append(RulePair(dropped.id, kept.id, "spelling"))
    short = abbreviation(item.name)
    for other in names.get(short, ()) if short else ():
        found.append(RulePair(other.id, item.id, "abbreviation"))
    for other in shorts.get(normalize_concept_name(item.name), ()):
        found.append(RulePair(item.id, other.id, "abbreviation"))
    return [pair for pair in found if pair.drop != pair.keep]


def rule_pairs(new: Iterable[Concept], known: Iterable[Concept]) -> tuple[RulePair, ...]:
    index = _index(known)
    seen: set[frozenset[str]] = set()
    result: list[RulePair] = []
    for item in sorted(new, key=lambda c: (c.created_at, c.id)):
        for pair in _pairs_for(item, index):
            key = frozenset((pair.drop, pair.keep))
            if key not in seen:
                seen.add(key)
                result.append(pair)
    return tuple(result)
