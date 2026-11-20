"""论文的发表载体：用户导入的分区与影响因子，加上快照里的开放指标。列表一次批量取快照。"""

from collections.abc import Callable, Iterable

from litgleaner.application.context import AppContext
from litgleaner.domain.paper import Paper
from litgleaner.domain.venues import Publication, normalize_issn, publication

Merge = Callable[[str | None, Publication | None], Publication | None]


def user_publication(ctx: AppContext, paper: Paper) -> Publication | None:
    return publication(ctx.venue_catalog.match(paper.issn, paper.venue), None)


def _key(issn: str | None, current: Publication | None) -> str | None:
    return (current.issn if current else None) or normalize_issn(issn)


def open_merger(ctx: AppContext, items: Iterable[tuple[str | None, Publication | None]]) -> Merge:
    keys = {key for issn, current in items if (key := _key(issn, current))}
    records = ctx.store.venues.lookup(keys) if keys else {}

    def merge(issn: str | None, current: Publication | None) -> Publication | None:
        key = _key(issn, current)
        record = records.get(key) if key else None
        return publication(current, record) if record else current

    return merge


def paper_publication(ctx: AppContext, paper: Paper) -> Publication | None:
    current = user_publication(ctx, paper)
    return open_merger(ctx, ((paper.issn, current),))(paper.issn, current)
