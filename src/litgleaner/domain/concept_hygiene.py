import re
import unicodedata
from collections.abc import Sequence

from litgleaner.domain.concept_keys import loose_key
from litgleaner.domain.knowledge import normalize_concept_name

_NOISE = frozenset(
    loose_key(term)
    for term in """
ablation study|ablation studies|baseline|baseline model|proposed method|proposed framework|
proposed approach|
experimental setup|experimental results|evaluation framework|literature review|case study|
case studies|
future work|hyperparameter|state of the art|sensitivity analysis|statistical significance|
introduction|abstract|related work|methodology|conclusion|references|
消融实验|实验结果|实验设置|本文方法|对比实验|基线模型|案例分析|未来工作|参数设置|
引言|摘要|相关工作|结论|参考文献
""".replace("\n", "").split("|")
)
_EXPANDED = re.compile(r"(.+?)\s*\(((?=[A-Z0-9-]*[A-Z])[A-Z0-9][A-Z0-9-]{1,9})\)$")


def _generic(name: str) -> bool:
    key = loose_key(name.strip(" \t:：.。!?！？"))
    return key in _NOISE or not any(char.isalpha() for char in key)


def is_noise_concept_name(name: str) -> bool:
    name = unicodedata.normalize("NFKC", name).strip()
    expanded = _EXPANDED.fullmatch(name)
    return _generic(expanded[1] if expanded else name) or (
        expanded is None and len(re.findall(r"\S+", name, flags=re.ASCII)) > 7
    )


def deduplicate_paper_concepts(names: Sequence[str]) -> tuple[tuple[int, ...], ...]:
    """Group verified locations by spelling and unambiguous expanded acronyms."""
    normalized = [unicodedata.normalize("NFKC", name).strip() for name in names]
    keys = [loose_key(name) for name in normalized]
    expansions: dict[str, set[str]] = {}
    for name, key in zip(normalized, keys, strict=True):
        if expanded := _EXPANDED.fullmatch(name):
            expansions.setdefault(normalize_concept_name(expanded[2]), set()).add(key)
    groups: dict[str, list[int]] = {}
    for index, key in enumerate(keys):
        matches = expansions.get(normalize_concept_name(normalized[index]), set())
        canonical = next(iter(matches)) if len(matches) == 1 else key
        groups.setdefault(canonical, []).append(index)
    return tuple(tuple(group) for group in groups.values())
