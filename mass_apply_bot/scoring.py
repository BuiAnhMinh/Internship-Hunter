from __future__ import annotations

import re

from .models import CandidateProfile, JobRecord, JobSource, ScoreResult

EARLY_CAREER_TERMS = [
    "intern",
    "internship",
    "graduate",
    "grad",
    "junior",
    "entry level",
    "early career",
    "associate",
    "new grad",
    "student",
    "undergraduate",
    "university",
]

TECHNICAL_ROLE_TERMS = [
    "software engineer",
    "software developer",
    "backend engineer",
    "backend developer",
    "frontend engineer",
    "frontend developer",
    "full stack",
    "full-stack",
    "web engineer",
    "application engineer",
    "platform engineer",
    "systems engineer",
    "product engineer",
    "site reliability engineer",
    "sre",
    "engineer",
    "developer",
]

TECH_PROGRAM_TERMS = [
    "technology graduate",
    "graduate program",
    "graduate programme",
    "tech graduate",
    "engineering graduate",
    "computer science internship",
    "engineering intern",
]

LEADERSHIP_TERMS = [
    "senior",
    "staff",
    "principal",
    "manager",
    "lead",
    "director",
    "head of",
    "architect",
    "vp",
    "vice president",
]

NON_TARGET_TERMS = [
    "designer",
    "design",
    "sales",
    "marketing",
    "account executive",
    "consultant",
    "recruiter",
    "partnership",
    "customer success",
    "functional lead",
    "leasing",
]


def _normalize(text: str) -> str:
    lowered = (text or "").lower().replace("full-stack", "full stack")
    return re.sub(r"[^a-z0-9]+", " ", lowered).strip()


def _match_terms(text: str, terms: list[str]) -> list[str]:
    normalized_text = _normalize(text)
    padded_text = f" {normalized_text} "
    matches: list[str] = []
    for term in terms:
        normalized_term = _normalize(term)
        if normalized_term and f" {normalized_term} " in padded_text:
            matches.append(term)
    return matches


def _unique_hits(text: str, terms: list[str]) -> list[str]:
    return sorted(set(_match_terms(text, terms)))


def passes_source_filters(job: JobRecord, source: JobSource) -> bool:
    searchable = " ".join([job.title, job.company, job.location, job.description])
    title_text = job.title or ""

    if source.location_filters and not _match_terms(job.location or searchable, source.location_filters):
        return False
    if source.exclude_keywords and _match_terms(searchable, source.exclude_keywords):
        return False
    if source.title_exclude_keywords and _match_terms(title_text, source.title_exclude_keywords):
        return False

    bucket_filters_present = any(
        [
            source.early_career_keywords,
            source.technical_keywords,
            source.title_include_keywords,
        ]
    )
    if source.require_early_career_match and source.early_career_keywords and not _match_terms(searchable, source.early_career_keywords):
        return False
    if source.technical_keywords and not _match_terms(searchable, source.technical_keywords):
        return False
    if source.title_include_keywords and not _match_terms(title_text, source.title_include_keywords):
        return False

    if not bucket_filters_present and source.include_keywords and not _match_terms(searchable, source.include_keywords):
        return False
    return True


def score_job(job: JobRecord, profile: CandidateProfile) -> ScoreResult:
    title_text = job.title or ""
    searchable = " ".join([job.title, job.company, job.location, job.description])
    score = 0.0
    reasons: list[str] = []

    early_career_hits = _unique_hits(searchable, EARLY_CAREER_TERMS)
    title_early_career_hits = _unique_hits(title_text, EARLY_CAREER_TERMS)
    if title_early_career_hits:
        score += 30
        reasons.append(f"early-career title signal: {', '.join(title_early_career_hits)}")
    elif early_career_hits:
        score += 16
        reasons.append(f"early-career description signal: {', '.join(early_career_hits)}")
    else:
        score -= 18
        reasons.append("no early-career signal")

    technical_title_hits = _unique_hits(title_text, TECHNICAL_ROLE_TERMS)
    technical_hits = _unique_hits(searchable, TECHNICAL_ROLE_TERMS)
    if technical_title_hits:
        score += 20
        reasons.append(f"technical title fit: {', '.join(technical_title_hits)}")
    elif technical_hits:
        score += 10
        reasons.append(f"technical description fit: {', '.join(technical_hits)}")

    tech_program_hits = _unique_hits(searchable, TECH_PROGRAM_TERMS)
    if tech_program_hits:
        score += 12
        reasons.append(f"tech program signal: {', '.join(tech_program_hits)}")

    target_hits = _unique_hits(searchable, profile.target_keywords)
    if target_hits:
        bonus = min(len(target_hits) * 6, 24)
        score += bonus
        reasons.append(f"target keywords: {', '.join(target_hits)}")

    skill_hits = _unique_hits(searchable, profile.skills)
    if skill_hits:
        bonus = min(len(skill_hits) * 3, 18)
        score += bonus
        reasons.append(f"skill overlap: {', '.join(skill_hits)}")

    location_hits = _unique_hits(job.location, profile.preferred_locations)
    if location_hits:
        score += 10
        reasons.append(f"preferred location: {', '.join(location_hits)}")
    elif profile.preferred_locations:
        score -= 6
        reasons.append("location outside preferred list")

    company_hits = _unique_hits(job.company, profile.preferred_companies)
    if company_hits:
        score += 12
        reasons.append(f"preferred company: {', '.join(company_hits)}")

    leadership_hits = _unique_hits(title_text, LEADERSHIP_TERMS + profile.exclude_keywords)
    if leadership_hits:
        penalty = min(len(leadership_hits) * 22, 66)
        score -= penalty
        reasons.append(f"seniority mismatch: {', '.join(leadership_hits)}")

    excluded_hits = _unique_hits(searchable, profile.exclude_keywords)
    extra_excluded_hits = [term for term in excluded_hits if term not in leadership_hits]
    if extra_excluded_hits:
        penalty = min(len(extra_excluded_hits) * 18, 36)
        score -= penalty
        reasons.append(f"profile excludes: {', '.join(extra_excluded_hits)}")

    non_target_hits = _unique_hits(title_text, NON_TARGET_TERMS)
    if non_target_hits and not technical_title_hits:
        penalty = min(len(non_target_hits) * 20, 40)
        score -= penalty
        reasons.append(f"non-target title signals: {', '.join(non_target_hits)}")

    if not job.url:
        score -= 20
        reasons.append("missing apply URL")

    return ScoreResult(score=max(round(score, 2), 0.0), reasons=reasons)
