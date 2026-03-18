from __future__ import annotations

from dataclasses import dataclass

from .models import CandidateProfile, JobRecord, JobSource
from .scoring import score_job
from .sources import fetch_jobs
from .storage import JobStore


@dataclass(slots=True)
class DiscoveryResult:
    discovered: int
    inserted: int
    updated: int
    errors: list[str]


def _dedupe_jobs(jobs: list[JobRecord]) -> list[JobRecord]:
    unique: dict[str, JobRecord] = {}
    for job in jobs:
        key = (job.url or f"{job.company}|{job.title}|{job.location}").strip().lower()
        existing = unique.get(key)
        if existing is None or job.score > existing.score:
            unique[key] = job
    return list(unique.values())


def discover_jobs(
    store: JobStore,
    sources: list[JobSource],
    profile: CandidateProfile,
) -> DiscoveryResult:
    fetched_jobs, errors = fetch_jobs(sources)
    for job in fetched_jobs:
        result = score_job(job, profile)
        job.score = result.score
        job.score_explanation = "; ".join(result.reasons)
    deduped = _dedupe_jobs(fetched_jobs)
    counts = store.upsert_jobs(deduped)
    return DiscoveryResult(
        discovered=len(deduped),
        inserted=counts["inserted"],
        updated=counts["updated"],
        errors=errors,
    )
