from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .models import CandidateProfile, JobSource, WorkflowConfig, WorkflowStep

_LOADED_ENV_FILES: set[Path] = set()


def _expand_env(value: Any) -> Any:
    if isinstance(value, str):
        return os.path.expandvars(value)
    if isinstance(value, list):
        return [_expand_env(item) for item in value]
    if isinstance(value, dict):
        return {key: _expand_env(item) for key, item in value.items()}
    return value


def _parse_env_line(line: str) -> tuple[str, str] | None:
    stripped = line.strip()
    if not stripped or stripped.startswith("#") or "=" not in stripped:
        return None
    key, raw_value = stripped.split("=", 1)
    key = key.strip()
    value = raw_value.strip()
    if not key:
        return None
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        value = value[1:-1]
    return key, value


def _load_env_file(path: Path) -> None:
    resolved = path.resolve()
    if resolved in _LOADED_ENV_FILES or not resolved.exists():
        return
    with resolved.open(encoding="utf-8") as handle:
        for line in handle:
            parsed = _parse_env_line(line)
            if parsed is None:
                continue
            key, value = parsed
            os.environ.setdefault(key, value)
    _LOADED_ENV_FILES.add(resolved)


def _load_env_near(path: Path) -> None:
    directories: list[Path] = []
    current = path.parent.resolve() if path.is_file() else path.resolve()
    while True:
        directories.append(current)
        if current.parent == current:
            break
        current = current.parent
    cwd = Path.cwd().resolve()
    if cwd not in directories:
        directories.insert(0, cwd)
    for directory in directories:
        _load_env_file(directory / ".env")
        _load_env_file(directory / ".env.local")


def _load_json(path: str | Path) -> tuple[dict[str, Any], Path]:
    resolved = Path(path).expanduser().resolve()
    _load_env_near(resolved)
    with resolved.open(encoding="utf-8") as handle:
        raw = json.load(handle)
    return _expand_env(raw), resolved


def _resolve_asset_paths(value: Any, asset_root: Path) -> Any:
    if isinstance(value, str):
        asset_path = Path(value)
        if asset_path.is_absolute():
            return str(asset_path)
        return str((asset_root / asset_path).resolve())
    if isinstance(value, list):
        return [_resolve_asset_paths(item, asset_root) for item in value]
    if isinstance(value, dict):
        return {key: _resolve_asset_paths(item, asset_root) for key, item in value.items()}
    return value


def load_sources(path: str | Path) -> list[JobSource]:
    payload, _ = _load_json(path)
    sources = []
    for item in payload.get("sources", []):
        metadata = dict(item.get("metadata", {}))
        if "field_map" in item:
            metadata.setdefault("field_map", item["field_map"])
        if "results_path" in item:
            metadata.setdefault("results_path", item["results_path"])
        source = JobSource(
            name=item["name"],
            kind=item["kind"],
            identifier=item.get("identifier", ""),
            company=item.get("company", ""),
            url=item.get("url", ""),
            results_path=item.get("results_path", ""),
            field_map=item.get("field_map", {}),
            location_filters=item.get("location_filters", []),
            early_career_keywords=item.get("early_career_keywords", []),
            require_early_career_match=item.get("require_early_career_match", False),
            technical_keywords=item.get("technical_keywords", []),
            title_include_keywords=item.get("title_include_keywords", []),
            title_exclude_keywords=item.get("title_exclude_keywords", []),
            include_keywords=item.get("include_keywords", []),
            exclude_keywords=item.get("exclude_keywords", []),
            metadata=metadata,
        )
        sources.append(source)
    return sources


def load_profile(path: str | Path) -> CandidateProfile:
    payload, resolved = _load_json(path)
    asset_root = resolved.parent
    assets = _resolve_asset_paths(payload.get("assets", {}), asset_root)
    return CandidateProfile(
        first_name=payload.get("first_name", ""),
        last_name=payload.get("last_name", ""),
        preferred_name=payload.get("preferred_name", ""),
        email=payload.get("email", ""),
        phone=payload.get("phone", ""),
        preferred_locations=payload.get("preferred_locations", []),
        target_keywords=payload.get("target_keywords", []),
        preferred_companies=payload.get("preferred_companies", []),
        exclude_keywords=payload.get("exclude_keywords", []),
        skills=payload.get("skills", []),
        address=payload.get("address", {}),
        links=payload.get("links", {}),
        work_authorization=payload.get("work_authorization", {}),
        education=payload.get("education", {}),
        preferences=payload.get("preferences", {}),
        assets=assets,
        resume_rules=payload.get("resume_rules", []),
        question_bank=payload.get("question_bank", {}),
        answers=payload.get("answers", {}),
    )


def load_workflow(path: str | Path) -> WorkflowConfig:
    payload, _ = _load_json(path)
    steps = []
    for item in payload.get("steps", []):
        steps.append(
            WorkflowStep(
                action=item["action"],
                selector=item.get("selector", ""),
                value=item.get("value", ""),
                optional=item.get("optional", False),
                timeout_ms=item.get("timeout_ms", 15_000),
                description=item.get("description", ""),
                full_page=item.get("full_page", True),
            )
        )
    return WorkflowConfig(name=payload.get("name", "workflow"), steps=steps)
