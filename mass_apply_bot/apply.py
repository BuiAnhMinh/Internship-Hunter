from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .models import CandidateProfile, WorkflowConfig, WorkflowStep


PLACEHOLDER_PATTERN = re.compile(r"\{([^{}]+)\}")
CANONICAL_FIELD_LABELS = {
    "first_name": ["First Name", "Given Name"],
    "last_name": ["Last Name", "Family Name", "Surname"],
    "full_name": ["Full Name", "Name"],
    "preferred_name": ["Preferred Name"],
    "email": ["Email", "Email Address"],
    "phone": ["Phone", "Phone Number", "Mobile"],
    "linkedin_url": ["LinkedIn", "LinkedIn URL", "LinkedIn Profile"],
    "github_url": ["GitHub", "GitHub URL"],
    "address_line_1": ["Address", "Address Line 1", "Street Address"],
    "address_line_2": ["Address Line 2", "Apartment", "Unit"],
    "city": ["City", "Suburb", "Town"],
    "state_region": ["State", "Region", "Province"],
    "postcode": ["Postcode", "Postal Code", "ZIP Code"],
    "country": ["Country"],
    "university": ["University", "School"],
    "degree": ["Degree"],
    "major": ["Major", "Field of Study"],
    "graduation_date": ["Graduation Date"],
    "graduation_year": ["Graduation Year"],
    "salary_expectation": ["Salary Expectation", "Desired Salary"],
    "earliest_start_date": ["Start Date", "Earliest Start Date", "Available Start Date"],
    "notice_period": ["Notice Period"],
}


def _resolve_path(context: dict[str, Any], path: str) -> Any:
    current: Any = context
    for segment in path.split("."):
        if isinstance(current, dict):
            current = current.get(segment, "")
        else:
            return ""
    return current


def render_template(value: Any, context: dict[str, Any]) -> Any:
    if isinstance(value, str):
        def replace(match: re.Match[str]) -> str:
            resolved = _resolve_path(context, match.group(1))
            return "" if resolved is None else str(resolved)

        return PLACEHOLDER_PATTERN.sub(replace, value)
    if isinstance(value, list):
        return [render_template(item, context) for item in value]
    if isinstance(value, dict):
        return {key: render_template(item, context) for key, item in value.items()}
    return value


def build_context(job: dict[str, Any], profile: CandidateProfile) -> dict[str, Any]:
    profile_context = profile.to_context()
    profile_context["selected_assets"] = _select_assets(job, profile)
    return {
        "job": job,
        "profile": profile_context,
    }


def validate_workflow_compatibility(job: dict[str, Any], workflow: WorkflowConfig) -> None:
    url = str(job.get("url", "") or "")
    host = (urlparse(url).hostname or "").lower()
    workflow_name = workflow.name.lower()

    if "greenhouse" in workflow_name:
        if "job-boards.greenhouse.io" not in host and "boards.greenhouse.io" not in host:
            raise ValueError(
                "The greenhouse-basic workflow expects a Greenhouse-hosted apply page. "
                f"This job uses '{host or 'an unknown host'}', so it likely needs a custom workflow."
            )

    if "lever" in workflow_name:
        if host != "jobs.lever.co":
            raise ValueError(
                "The lever-basic workflow expects a Lever-hosted apply page. "
                f"This job uses '{host or 'an unknown host'}', so it likely needs a custom workflow."
            )


def _locator(page: Any, selector: str) -> Any:
    return page.locator(selector).first


def _normalize_token(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (text or "").lower())


def _select_assets(job: dict[str, Any], profile: CandidateProfile) -> dict[str, str]:
    selected = dict(profile.assets)
    searchable = " ".join(
        [
            str(job.get("title", "")),
            str(job.get("company", "")),
            str(job.get("description", "")),
        ]
    ).lower()
    selected_resume_key = "resume"
    for rule in profile.resume_rules:
        asset_key = str(rule.get("asset", "")).strip()
        keywords = [str(keyword).lower() for keyword in rule.get("keywords", [])]
        if not asset_key or asset_key not in profile.assets:
            continue
        if any(keyword and keyword in searchable for keyword in keywords):
            selected_resume_key = asset_key
            break
    if "resume" in profile.assets:
        selected["resume"] = profile.assets.get(selected_resume_key, profile.assets["resume"])
    selected["resume_key"] = selected_resume_key
    return selected


def _resolve_profile_field(context: dict[str, Any], field_key: str) -> Any:
    profile = context.get("profile", {})
    for container_key in ["fields", "answers", "question_bank", "links", "preferences", "education", "work_authorization"]:
        container = profile.get(container_key, {})
        if isinstance(container, dict) and field_key in container:
            return container[field_key]
    return profile.get(field_key, "")


def _candidate_texts(field_key: str) -> list[str]:
    labels = list(CANONICAL_FIELD_LABELS.get(field_key, []))
    normalized = field_key.replace("_url", "").replace("_", " ")
    if normalized.title() not in labels:
        labels.append(normalized.title())
    return labels


def _candidate_selectors(field_key: str) -> list[str]:
    pieces = {part for part in field_key.replace("_url", "").split("_") if part}
    selectors: list[str] = []
    for piece in sorted(pieces):
        selectors.extend(
            [
                f"[name*='{piece}']",
                f"[id*='{piece}']",
                f"[placeholder*='{piece}']",
                f"[aria-label*='{piece}']",
                f"[data-qa*='{piece}']",
            ]
        )
    return selectors


def _existing_locator(page: Any, selector: str) -> Any | None:
    locator = page.locator(selector).first
    try:
        if locator.count() > 0:
            return locator
    except Exception:
        return None
    return None


def _find_canonical_locator(page: Any, field_key: str) -> Any:
    for label in _candidate_texts(field_key):
        locator = page.get_by_label(label, exact=False).first
        try:
            if locator.count() > 0:
                return locator
        except Exception:
            continue
    for selector in _candidate_selectors(field_key):
        locator = _existing_locator(page, selector)
        if locator is not None:
            return locator
    raise ValueError(f"Could not find a field for canonical key '{field_key}'")


def _fill_locator(locator: Any, value: Any, timeout_ms: int) -> None:
    tag_name = locator.evaluate("(el) => el.tagName.toLowerCase()")
    input_type = locator.evaluate("(el) => (el.getAttribute('type') || '').toLowerCase()")
    rendered = "" if value is None else str(value)
    if tag_name == "select":
        locator.select_option(value=rendered, timeout=timeout_ms)
        return
    if input_type == "checkbox":
        if rendered.lower() in {"yes", "true", "1"}:
            locator.check(timeout=timeout_ms)
        else:
            locator.uncheck(timeout=timeout_ms)
        return
    locator.fill(rendered, timeout=timeout_ms)


def _extract_fields(page: Any) -> list[dict[str, Any]]:
    return page.evaluate(
        """
        () => {
          const elements = Array.from(document.querySelectorAll('input, select, textarea'));
          return elements
            .map((el) => {
              const rect = el.getBoundingClientRect();
              if (rect.width === 0 || rect.height === 0) return null;
              const labels = el.labels ? Array.from(el.labels).map((label) => label.innerText.trim()).filter(Boolean) : [];
              const tag = el.tagName.toLowerCase();
              const options = tag === 'select'
                ? Array.from(el.options).slice(0, 20).map((option) => ({
                    value: option.value,
                    label: option.textContent.trim()
                  }))
                : [];
              return {
                tag,
                type: el.getAttribute('type') || '',
                name: el.getAttribute('name') || '',
                id: el.id || '',
                placeholder: el.getAttribute('placeholder') || '',
                aria_label: el.getAttribute('aria-label') || '',
                required: Boolean(el.required),
                labels,
                options
              };
            })
            .filter(Boolean);
        }
        """
    )


def _guess_canonical_key(field: dict[str, Any]) -> str:
    searchable = " ".join(
        [
            field.get("name", ""),
            field.get("id", ""),
            field.get("placeholder", ""),
            field.get("aria_label", ""),
            " ".join(field.get("labels", [])),
        ]
    )
    normalized = _normalize_token(searchable)
    for key, labels in CANONICAL_FIELD_LABELS.items():
        if _normalize_token(key) in normalized:
            return key
        for label in labels:
            if _normalize_token(label) in normalized:
                return key
    return ""


def _run_step(page: Any, step: WorkflowStep, context: dict[str, Any]) -> str:
    action = step.action
    selector = render_template(step.selector, context)
    value = render_template(step.value, context)
    if action == "goto":
        page.goto(value, wait_until="domcontentloaded", timeout=step.timeout_ms)
        return f"goto {value}"
    if action == "wait_for":
        _locator(page, selector).wait_for(timeout=step.timeout_ms)
        return f"wait_for {selector}"
    if action == "assert_visible":
        _locator(page, selector).wait_for(state="visible", timeout=step.timeout_ms)
        return f"assert_visible {selector}"
    if action == "fill":
        _locator(page, selector).fill(value, timeout=step.timeout_ms)
        return f"fill {selector}"
    if action == "fill_canonical":
        field_key = str(value).strip()
        resolved_value = _resolve_profile_field(context, field_key)
        locator = _find_canonical_locator(page, field_key)
        _fill_locator(locator, resolved_value, step.timeout_ms)
        return f"fill_canonical {field_key}"
    if action == "click":
        _locator(page, selector).click(timeout=step.timeout_ms)
        return f"click {selector}"
    if action == "upload":
        file_path = Path(value).expanduser().resolve()
        if not file_path.exists():
            raise FileNotFoundError(f"Upload file does not exist: {file_path}")
        page.set_input_files(selector, str(file_path), timeout=step.timeout_ms)
        return f"upload {selector}"
    if action == "select":
        _locator(page, selector).select_option(value=value, timeout=step.timeout_ms)
        return f"select {selector}"
    if action == "check":
        _locator(page, selector).check(timeout=step.timeout_ms)
        return f"check {selector}"
    if action == "press":
        _locator(page, selector).press(value, timeout=step.timeout_ms)
        return f"press {selector}"
    if action == "sleep":
        duration_seconds = float(value) / 1000 if str(value).isdigit() else float(value)
        time.sleep(duration_seconds)
        return f"sleep {duration_seconds}s"
    if action == "screenshot":
        output = Path(value).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(output), full_page=step.full_page)
        return f"screenshot {output}"
    if action == "extract_fields":
        output_path = Path(str(value)).expanduser().resolve() if value else None
        fields = _extract_fields(page)
        enriched_fields = []
        for field in fields:
            enriched = dict(field)
            enriched["canonical_match"] = _guess_canonical_key(field)
            enriched_fields.append(enriched)
        if output_path is not None:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(json.dumps(enriched_fields, indent=2), encoding="utf-8")
        return f"extract_fields count={len(enriched_fields)}"
    if action == "pause_for_review":
        message = str(value or "Review the page, then press Enter to continue.")
        try:
            input(f"{message}\n")
        except EOFError as exc:
            raise RuntimeError("pause_for_review requires an interactive terminal.") from exc
        return "pause_for_review"
    raise ValueError(f"Unsupported workflow action: {action}")


def run_workflow(
    *,
    job: dict[str, Any],
    profile: CandidateProfile,
    workflow: WorkflowConfig,
    headed: bool = False,
    slow_ms: int = 0,
    dry_run: bool = False,
) -> list[str]:
    context = build_context(job, profile)
    logs: list[str] = []
    if dry_run:
        for step in workflow.steps:
            rendered_selector = render_template(step.selector, context)
            rendered_value = render_template(step.value, context)
            summary = f"{step.action}"
            if rendered_selector:
                summary += f" selector={rendered_selector}"
            if rendered_value:
                summary += f" value={rendered_value}"
            logs.append(summary)
        return logs

    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise RuntimeError("Playwright is not installed. Run `pip install -e .` first.") from exc

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=not headed, slow_mo=slow_ms)
        page = browser.new_page()
        try:
            for index, step in enumerate(workflow.steps, start=1):
                try:
                    step_log = _run_step(page, step, context)
                    logs.append(f"{index}. {step_log}")
                except Exception:
                    if step.optional:
                        logs.append(f"{index}. skipped optional step {step.action}")
                        continue
                    raise
        finally:
            browser.close()
    return logs
