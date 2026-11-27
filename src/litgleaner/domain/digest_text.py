"""私有摘要字段的纯文本语义，渠道适配器负责布局及大小限制。"""

from litgleaner.domain.digest import DigestView, PaperCard

ACCESS_LABELS = {"oa": "开放获取", "campus": "需校园网访问", "missing": "暂无全文"}


def private_details(card: PaperCard) -> tuple[str, ...]:
    lines = [ACCESS_LABELS[card.fulltext_access]]
    lines.extend(f"研究目标：{link.goal_text}；可复用：{link.reuse}" for link in card.goal_links)
    lines.extend(
        f"作者原话{f'（第 {item.page} 页）' if item.page is not None else ''}：{item.quote}"
        for item in card.sourced_quotes
    )
    if not card.sourced_quotes:
        lines.extend(f"作者原话：{quote}" for quote in card.quotes)
    return tuple(lines)


def review_details(view: DigestView) -> tuple[str, ...]:
    if view.visibility != "private":
        return ()
    lines = [f"你还有 {view.backlog_count} 篇待读"] if view.backlog_count else []
    review = view.review
    if view.kind != "review" or review is None:
        return tuple(lines)
    lines.append(f"本周推送 {review.pushed_count} 篇，已读 {review.read_count} 篇")
    if review.overdue_ids:
        lines.append(f"超过 7 天未读的必读论文：{len(review.overdue_ids)} 篇")
    lines.extend(
        f"模型概括：{item.text} [{', '.join(item.paper_ids)}]" for item in review.statements
    )
    for recall in review.recalls:
        lines.append(f"到期复习：{recall.name}")
        if recall.question:
            lines.append(f"回忆问题：{recall.question}")
        if recall.answer:
            lines.append(f"你上次的回答：{recall.answer}")
        if recall.paper_title:
            lines.append(f"来源论文：{recall.paper_title}")
    return tuple(lines)
