from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

JOB_STATUSES = {
    "not_applied",
    "applied",
    "oa_received",
    "interview",
    "final_round",
    "rejected",
    "offer",
}


@dataclass(slots=True)
class JobSource:
    name: str
    kind: str
    identifier: str = ""
    company: str = ""
    url: str = ""
    results_path: str = ""
    field_map: dict[str, str] = field(default_factory=dict)
    location_filters: list[str] = field(default_factory=list)
    early_career_keywords: list[str] = field(default_factory=list)
    require_early_career_match: bool = False
    technical_keywords: list[str] = field(default_factory=list)
    title_include_keywords: list[str] = field(default_factory=list)
    title_exclude_keywords: list[str] = field(default_factory=list)
    include_keywords: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(slots=True)
class CandidateProfile:
    first_name: str = ""
    last_name: str = ""
    preferred_name: str = ""
    email: str = ""
    phone: str = ""
    preferred_locations: list[str] = field(default_factory=list)
    target_keywords: list[str] = field(default_factory=list)
    preferred_companies: list[str] = field(default_factory=list)
    exclude_keywords: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    address: dict[str, Any] = field(default_factory=dict)
    links: dict[str, str] = field(default_factory=dict)
    work_authorization: dict[str, Any] = field(default_factory=dict)
    education: dict[str, Any] = field(default_factory=dict)
    preferences: dict[str, Any] = field(default_factory=dict)
    assets: dict[str, str] = field(default_factory=dict)
    resume_rules: list[dict[str, Any]] = field(default_factory=list)
    question_bank: dict[str, str] = field(default_factory=dict)
    answers: dict[str, str] = field(default_factory=dict)

    @property
    def full_name(self) -> str:
        return " ".join(part for part in [self.first_name, self.last_name] if part).strip()

    def canonical_fields(self) -> dict[str, Any]:
        address = self.address
        links = self.links
        work_auth = self.work_authorization
        education = self.education
        preferences = self.preferences
        return {
            "first_name": self.first_name,
            "last_name": self.last_name,
            "full_name": self.full_name,
            "preferred_name": self.preferred_name or self.first_name,
            "email": self.email,
            "phone": self.phone,
            "address_line_1": address.get("line1", ""),
            "address_line_2": address.get("line2", ""),
            "city": address.get("city", ""),
            "state_region": address.get("state", ""),
            "postcode": address.get("postcode", ""),
            "country": address.get("country", ""),
            "linkedin_url": links.get("linkedin", ""),
            "github_url": links.get("github", ""),
            "work_authorization_au": work_auth.get("au", ""),
            "need_visa_sponsorship": work_auth.get("needs_sponsorship", ""),
            "citizenship_status": work_auth.get("citizenship_status", ""),
            "university": education.get("university", ""),
            "degree": education.get("degree", ""),
            "major": education.get("major", ""),
            "gpa": education.get("gpa", ""),
            "graduation_month": education.get("graduation_month", ""),
            "graduation_year": education.get("graduation_year", ""),
            "graduation_date": education.get("graduation_date", ""),
            "earliest_start_date": preferences.get("earliest_start_date", ""),
            "salary_expectation": preferences.get("salary_expectation", ""),
            "willing_to_relocate": preferences.get("willing_to_relocate", ""),
            "work_modes": preferences.get("work_modes", []),
            "notice_period": preferences.get("notice_period", ""),
        }

    def to_context(self) -> dict[str, Any]:
        return {
            "first_name": self.first_name,
            "last_name": self.last_name,
            "full_name": self.full_name,
            "preferred_name": self.preferred_name or self.first_name,
            "email": self.email,
            "phone": self.phone,
            "preferred_locations": self.preferred_locations,
            "target_keywords": self.target_keywords,
            "preferred_companies": self.preferred_companies,
            "exclude_keywords": self.exclude_keywords,
            "skills": self.skills,
            "address": self.address,
            "links": self.links,
            "work_authorization": self.work_authorization,
            "education": self.education,
            "preferences": self.preferences,
            "assets": self.assets,
            "resume_rules": self.resume_rules,
            "question_bank": self.question_bank,
            "answers": self.answers,
            "fields": self.canonical_fields(),
        }


@dataclass(slots=True)
class JobRecord:
    external_id: str
    source_name: str
    company: str
    title: str
    location: str
    url: str
    description: str
    discovered_at: str
    last_seen_at: str
    status: str = "not_applied"
    score: float = 0.0
    score_explanation: str = ""
    notes: str = ""
    contact: str = ""
    applied_at: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_db_params(self) -> dict[str, Any]:
        return {
            "external_id": self.external_id,
            "source_name": self.source_name,
            "company": self.company,
            "title": self.title,
            "location": self.location,
            "url": self.url,
            "description": self.description,
            "discovered_at": self.discovered_at,
            "last_seen_at": self.last_seen_at,
            "status": self.status,
            "score": self.score,
            "score_explanation": self.score_explanation,
            "notes": self.notes,
            "contact": self.contact,
            "applied_at": self.applied_at,
            "metadata": self.metadata,
        }


@dataclass(slots=True)
class ScoreResult:
    score: float
    reasons: list[str]


@dataclass(slots=True)
class WorkflowStep:
    action: str
    selector: str = ""
    value: Any = ""
    optional: bool = False
    timeout_ms: int = 15_000
    description: str = ""
    full_page: bool = True


@dataclass(slots=True)
class WorkflowConfig:
    name: str
    steps: list[WorkflowStep]
