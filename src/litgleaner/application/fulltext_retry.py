from collections.abc import Iterable

from litgleaner.application.context import AppContext
from litgleaner.ports.store import Job, JobSpec


def pending_retries(
    ctx: AppContext, stage: str, *, scoped: Iterable[Job] | None = None
) -> dict[str, JobSpec]:
    jobs = ctx.store.jobs.list_by_status("pending", stage=stage) if scoped is None else scoped
    return {
        paper_id: JobSpec(job.key, job.stage, job.payload)
        for job in jobs
        if job.payload.get("retry_current") is True
        and isinstance(paper_id := job.payload.get("paper_id"), str)
    }
