"""Preview and requeue missing PDFs without starting model calls."""

from litgleaner.application.context import AppContext
from litgleaner.application.stages.fulltext import acquire_job
from litgleaner.application.survey_jobs import child_prefix
from litgleaner.domain.errors import NotFound
from litgleaner.ports.store import Job


def preview_missing(ctx: AppContext, topic_id: str | None = None) -> tuple[str, ...]:
    if topic_id is None:
        return ctx.store.papers.papers_missing_pdf()
    if (topic := ctx.topics.get(topic_id)) is None:
        raise NotFound("未找到主题")
    return ctx.store.papers.papers_missing_pdf(topic_id, topic_hash=topic.topic_hash)


def _matching_child(
    ctx: AppContext, child: Job, papers: frozenset[str], topic_id: str | None
) -> str | None:
    if child.stage != "survey_child" or child.payload.get("paper_id") not in papers:
        return None
    run_id = child.payload.get("survey_run_id")
    iteration = child.payload.get("survey_iteration")
    if not isinstance(run_id, str) or type(iteration) is not int:
        return None
    if not child.key.startswith(child_prefix(run_id, iteration, "acquire")):
        return None
    parent = ctx.store.jobs.get(f"survey:{run_id}")
    work = ctx.store.surveys.get_work(run_id, iteration)
    if parent is None or parent.status != "pending" or work is None:
        return None
    if (topic_id is not None and work.topic_id != topic_id) or ctx.store.surveys.round_for(
        run_id, iteration
    ) is not None:
        return None
    return parent.key


def _retry_survey_children(
    ctx: AppContext, papers: frozenset[str], topic_id: str | None, now: str
) -> None:
    jobs = ctx.store.jobs
    for child in (*jobs.list_by_status("pending"), *jobs.list_by_status("dead")):
        if child.status == "pending" and not (child.last_error or "").startswith("WaitingForWork:"):
            continue
        if parent_key := _matching_child(ctx, child, papers, topic_id):
            if child.status == "dead":
                jobs.reopen(child.key, now)
            else:
                jobs.retry_waiting(child.key, now)
            jobs.reopen(parent_key, now)


def retry_missing(ctx: AppContext, topic_id: str | None = None) -> int:
    with ctx.store.atomic():
        papers = preview_missing(ctx, topic_id)
        now = ctx.now_iso()
        for paper_id in papers:
            spec = acquire_job(paper_id)
            if (job := ctx.store.jobs.get(spec.key)) is None:
                ctx.store.jobs.enqueue(spec, now)
            elif job.status != "pending" or job.last_error is not None:
                ctx.store.jobs.reopen(spec.key, now)
        if papers:
            _retry_survey_children(ctx, frozenset(papers), topic_id, now)
        return len(papers)
