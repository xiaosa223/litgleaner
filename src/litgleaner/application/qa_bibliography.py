"""问答使用的有限书目投影，供生成时读取及冻结后核验。"""

from litgleaner.application.stale_inputs import StaleInputs
from litgleaner.domain.identity import BIBLIOGRAPHIC_SCHEMES

Bibliography = dict[str, str | int | list[str]]


def bibliography(basis: StaleInputs, paper_id: str) -> Bibliography:
    paper = basis.papers[paper_id]
    fields: Bibliography = {}
    for key, value in (
        ("venue", paper.venue),
        ("issn", paper.issn),
        ("published_at", paper.published_at),
    ):
        if value:
            fields[key] = value if len(value) <= 160 else value[:159] + "…"
    if paper.authors:
        fields["authors"] = [
            name if len(name) <= 100 else name[:99] + "…" for name in paper.authors[:8]
        ]
        if len(paper.authors) > 8:
            fields["author_count"] = len(paper.authors)
    for scheme in BIBLIOGRAPHIC_SCHEMES:
        values = sorted(
            {
                alias.value
                for alias in basis.snapshot.aliases.get(paper_id, ())
                if alias.scheme == scheme and len(alias.value) <= 200
            }
        )
        if values:
            fields[scheme] = values[:2]
    return fields
