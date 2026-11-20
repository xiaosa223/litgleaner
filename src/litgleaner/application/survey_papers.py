from collections import Counter
from dataclasses import dataclass
from typing import Literal

from litgleaner.application.activity import Activity
from litgleaner.application.survey_venues import PaperVenue
from litgleaner.domain.keyword_filter import filter_keywords
from litgleaner.domain.timestamps import timestamp
from litgleaner.domain.topic import TopicQuery
from litgleaner.ports.survey_progress import PaperFact, ProgressJob

PAPER_LIMIT = 300
STAGES = ("triage", "acquire", "parse", "extract", "assess", "score")
PaperState = Literal["queued", "running", "done", "dropped", "failed", "waiting"]


@dataclass(frozen=True)
class PaperProgress:
    paper_id: str
    title: str
    stage: str
    state: PaperState
    note: str | None
    fulltext_source: str | None
    score: float | None
    pdf_missing: bool
    venue: str | None = None
    issn: str | None = None
    publication: PaperVenue | None = None


@dataclass(frozen=True)
class FulltextCount:
    provider: str
    count: int


@dataclass(frozen=True)
class Attention:
    provider: str | None
    message: str
    paper_id: str
    since: str


def waiting(job: ProgressJob) -> bool:
    return job.status == "pending" and bool(
        (job.last_error or "").startswith(("WaitingForWork:", "TaskBudgetExceeded:"))
        or job.first_deferred_at
    )


def job_stage(job: ProgressJob) -> str:
    parts = job.key.split(":", 4)
    return parts[3] if len(parts) > 3 else ""


def _attention(job: ProgressJob, paper_id: str) -> Attention:
    message = (job.last_error or "等待外部任务完成").removeprefix("WaitingForWork: ")
    return Attention(job.wait_source, message, paper_id, job.first_deferred_at or job.updated_at)


def _fact_stage(fact: PaperFact) -> str:
    if fact.score is not None:
        return "score"
    if fact.assessment_id is not None:
        return "assess"
    if fact.extraction_exists:
        return "extract"
    if fact.fulltext_status == "parsed":
        return "parse"
    if fact.fulltext_status is not None:
        return "acquire"
    return "triage"


def paper_progress(
    fact: PaperFact, jobs: tuple[ProgressJob, ...], active: tuple[Activity, ...], query: TopicQuery
) -> tuple[PaperProgress, Attention | None]:
    jobs = tuple(j for j in jobs if job_stage(j) in STAGES)
    active = tuple(a for a in active if a.stage in STAGES)
    stage = max(
        (_fact_stage(fact), *(job_stage(j) for j in jobs), *(a.stage for a in active)),
        key=STAGES.index,
    )
    latest = max(
        (j for j in jobs if job_stage(j) == stage),
        key=lambda j: timestamp(j.updated_at),
        default=None,
    )
    state: PaperState = "done" if stage != "triage" or fact.relevant is not None else "queued"
    note, attention = None, None
    if latest:
        state = "done" if latest.status == "done" else "queued"
        if latest.status == "dead" or (latest.status == "pending" and latest.last_error):
            state, note = "failed", latest.last_error
        if waiting(latest):
            state, note = "waiting", latest.last_error
            if stage == "acquire" and (latest.last_error or "").startswith("WaitingForWork:"):
                attention = _attention(latest, fact.paper_id)
                note = attention.message
    filtered = filter_keywords(fact.title, fact.abstract, query, cites_anchor=fact.cites_anchor)
    if fact.relevant is False or (fact.relevant is True and not filtered.passed):
        state = "dropped"
        note = fact.reason if fact.relevant is False else filtered.reason
        attention = None
    elif active:
        state, note, attention = "running", None, None
    pdf_missing = not fact.pdf_sha256 and (
        fact.fulltext_status is not None
        or any(job_stage(job) == "acquire" and job.status in {"done", "dead"} for job in jobs)
    )
    return PaperProgress(
        fact.paper_id,
        fact.title,
        stage,
        state,
        note[:160] if note else None,
        fact.provider if fact.pdf_sha256 else None,
        fact.score,
        pdf_missing,
        fact.venue,
        fact.issn,
    ), attention


def _group_jobs(
    facts: tuple[PaperFact, ...], jobs: tuple[ProgressJob, ...]
) -> dict[str, list[ProgressJob]]:
    assessments = {f.assessment_id: f.paper_id for f in facts if f.assessment_id is not None}
    grouped: dict[str, list[ProgressJob]] = {}
    for job in jobs:
        assessment_id = job.payload.get("assessment_id")
        paper_id = job.payload.get("paper_id")
        if paper_id is None and isinstance(assessment_id, int):
            paper_id = assessments.get(assessment_id)
        if paper_id:
            grouped.setdefault(str(paper_id), []).append(job)
    return grouped


def summarize(
    facts: tuple[PaperFact, ...],
    jobs: tuple[ProgressJob, ...],
    active: tuple[Activity, ...],
    query: TopicQuery,
) -> tuple[tuple[PaperProgress, ...], tuple[FulltextCount, ...], tuple[Attention, ...]]:
    grouped = _group_jobs(facts, jobs)
    rows, attention = [], []
    counts: Counter[str] = Counter()
    for fact in facts:
        paper_jobs = tuple(grouped.get(fact.paper_id, ()))
        activities = tuple(a for a in active if a.paper_id == fact.paper_id)
        row, notice = paper_progress(fact, paper_jobs, activities, query)
        latest = max(
            (
                timestamp(fact.changed_at),
                *(timestamp(j.updated_at) for j in paper_jobs),
                *(timestamp(a.since) for a in activities),
            )
        )
        rows.append((latest, fact.paper_id, row))
        if notice:
            attention.append(notice)
        if fact.pdf_sha256:
            if fact.provider:
                counts[fact.provider] += 1
        elif row.pdf_missing:
            counts["missing"] += 1
    rows.sort(key=lambda item: (item[0], item[1]), reverse=True)
    fulltext = tuple(FulltextCount(p, n) for p, n in sorted(counts.items()) if p != "missing")
    return (
        tuple(r[2] for r in rows[:PAPER_LIMIT]),
        (*fulltext, FulltextCount("missing", counts["missing"])),
        tuple(sorted(attention, key=lambda a: (timestamp(a.since), a.paper_id))),
    )
