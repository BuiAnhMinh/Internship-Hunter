from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from typing import Any

import requests

from .models import JobRecord, JobSource
from .scoring import passes_source_filters

USER_AGENT = "mass-apply-bot/0.1 (+personal internship tracker)"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _get_nested(payload: Any, path: str, default: Any = "") -> Any:
    if not path:
        return payload
    current = payload
    for segment in path.split("."):
        if isinstance(current, dict):
            current = current.get(segment, default)
        elif isinstance(current, list):
            try:
                current = current[int(segment)]
            except (ValueError, IndexError):
                return default
        else:
            return default
    return current if current is not None else default


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (list, tuple)):
        return " ".join(_as_text(item) for item in value if item is not None)
    if isinstance(value, dict):
        return " ".join(_as_text(item) for item in value.values() if item is not None)
    return str(value)


def _fetch_json(url: str, *, params: dict[str, Any] | None = None) -> Any:
    response = requests.get(
        url,
        params=params,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
        timeout=20,
    )
    response.raise_for_status()
    return response.json()


def _greenhouse_jobs(source: JobSource) -> list[JobRecord]:
    url = source.url or f"https://boards-api.greenhouse.io/v1/boards/{source.identifier}/jobs"
    payload = _fetch_json(url, params={"content": "true"})
    jobs: list[JobRecord] = []
    now = _utc_now_iso()
    for item in payload.get("jobs", []):
        job = JobRecord(
            external_id=str(item.get("id", "")),
            source_name=source.name,
            company=source.company or source.identifier,
            title=item.get("title", ""),
            location=_get_nested(item, "location.name", ""),
            url=item.get("absolute_url", ""),
            description=item.get("content", ""),
            discovered_at=now,
            last_seen_at=now,
            metadata={"kind": "greenhouse"},
        )
        if job.external_id and passes_source_filters(job, source):
            jobs.append(job)
    return jobs


def _lever_jobs(source: JobSource) -> list[JobRecord]:
    url = source.url or f"https://api.lever.co/v0/postings/{source.identifier}"
    payload = _fetch_json(url, params={"mode": "json"})
    jobs: list[JobRecord] = []
    now = _utc_now_iso()
    for item in payload:
        description = " ".join(
            filter(
                None,
                [
                    item.get("descriptionPlain", ""),
                    item.get("description", ""),
                    _as_text(item.get("lists", [])),
                ],
            )
        )
        job = JobRecord(
            external_id=str(item.get("id", "")),
            source_name=source.name,
            company=source.company or source.identifier,
            title=item.get("text", ""),
            location=_get_nested(item, "categories.location", ""),
            url=item.get("hostedUrl", "") or item.get("applyUrl", ""),
            description=description,
            discovered_at=now,
            last_seen_at=now,
            metadata={"kind": "lever", "team": _get_nested(item, "categories.team", "")},
        )
        if job.external_id and passes_source_filters(job, source):
            jobs.append(job)
    return jobs


def _json_feed_jobs(source: JobSource) -> list[JobRecord]:
    if not source.url:
        raise ValueError(f"json_feed source '{source.name}' requires a url")
    payload = _fetch_json(source.url)
    items = _get_nested(payload, source.results_path or source.metadata.get("results_path", ""), payload)
    if not isinstance(items, list):
        raise ValueError(f"json_feed source '{source.name}' results_path did not resolve to a list")
    field_map = source.field_map or source.metadata.get("field_map", {})
    now = _utc_now_iso()
    jobs: list[JobRecord] = []
    for item in items:
        job = JobRecord(
            external_id=_as_text(_get_nested(item, field_map.get("external_id", "id"))),
            source_name=source.name,
            company=source.company or _as_text(_get_nested(item, field_map.get("company", "company"), "")),
            title=_as_text(_get_nested(item, field_map.get("title", "title"))),
            location=_as_text(_get_nested(item, field_map.get("location", "location"), "")),
            url=_as_text(_get_nested(item, field_map.get("url", "url"), "")),
            description=_as_text(_get_nested(item, field_map.get("description", "description"), "")),
            discovered_at=now,
            last_seen_at=now,
            metadata={"kind": "json_feed"},
        )
        if job.external_id and passes_source_filters(job, source):
            jobs.append(job)
    return jobs


def _fetch_source(source: JobSource) -> list[JobRecord]:
    if source.kind == "greenhouse":
        return _greenhouse_jobs(source)
    if source.kind == "lever":
        return _lever_jobs(source)
    if source.kind == "json_feed":
        return _json_feed_jobs(source)
    raise ValueError(f"Unsupported source kind: {source.kind}")


def fetch_jobs(sources: list[JobSource]) -> tuple[list[JobRecord], list[str]]:
    jobs: list[JobRecord] = []
    errors: list[str] = []
    if not sources:
        return jobs, errors
    max_workers = min(len(sources), 8)
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        futures = {executor.submit(_fetch_source, source): source for source in sources}
        for future in as_completed(futures):
            source = futures[future]
            try:
                jobs.extend(future.result())
            except requests.RequestException as exc:
                errors.append(f"{source.name}: request failed: {exc}")
            except Exception as exc:
                errors.append(f"{source.name}: {exc}")
    return jobs, errors
