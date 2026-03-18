import unittest

from mass_apply_bot.apply import build_context, validate_workflow_compatibility
from mass_apply_bot.models import CandidateProfile, JobRecord, JobSource, WorkflowConfig
from mass_apply_bot.scoring import passes_source_filters, score_job


class ScoreJobTests(unittest.TestCase):
    def test_score_job_rewards_matching_intern_role(self) -> None:
        profile = CandidateProfile(
            first_name="Anh",
            last_name="Bui",
            email="anh@example.com",
            preferred_locations=["Melbourne"],
            target_keywords=["software engineer", "backend", "intern"],
            preferred_companies=["Canva"],
            exclude_keywords=["senior"],
            skills=["python", "sql", "docker"],
        )
        job = JobRecord(
            external_id="1",
            source_name="greenhouse",
            company="Canva",
            title="Software Engineer Intern",
            location="Melbourne, Australia",
            url="https://example.com/jobs/1",
            description="Build backend systems with Python, SQL, and Docker.",
            discovered_at="2026-03-18T00:00:00+00:00",
            last_seen_at="2026-03-18T00:00:00+00:00",
        )

        result = score_job(job, profile)

        self.assertGreaterEqual(result.score, 60)
        self.assertTrue(any("company" in reason for reason in result.reasons))
        self.assertTrue(any("location" in reason for reason in result.reasons))

    def test_score_job_penalizes_excluded_titles(self) -> None:
        profile = CandidateProfile(
            first_name="Anh",
            last_name="Bui",
            email="anh@example.com",
            exclude_keywords=["senior", "staff"],
        )
        job = JobRecord(
            external_id="2",
            source_name="greenhouse",
            company="Example",
            title="Senior Staff Backend Engineer",
            location="Melbourne",
            url="https://example.com/jobs/2",
            description="Distributed systems role.",
            discovered_at="2026-03-18T00:00:00+00:00",
            last_seen_at="2026-03-18T00:00:00+00:00",
        )

        result = score_job(job, profile)

        self.assertLessEqual(result.score, 5)
        self.assertTrue(any("seniority" in reason or "exclude" in reason for reason in result.reasons))

    def test_bucket_filter_requires_early_career_and_technical_match(self) -> None:
        source = JobSource(
            name="test-source",
            kind="lever",
            early_career_keywords=["intern", "graduate", "junior", "associate"],
            require_early_career_match=True,
            technical_keywords=["software engineer", "engineer", "developer"],
            title_exclude_keywords=["lead", "manager"],
        )
        matching_job = JobRecord(
            external_id="3",
            source_name="test-source",
            company="Example",
            title="Associate Software Engineer",
            location="Melbourne",
            url="https://example.com/jobs/3",
            description="Early career engineering role.",
            discovered_at="2026-03-18T00:00:00+00:00",
            last_seen_at="2026-03-18T00:00:00+00:00",
        )
        non_matching_job = JobRecord(
            external_id="4",
            source_name="test-source",
            company="Example",
            title="Lead Automation Engineer",
            location="Melbourne",
            url="https://example.com/jobs/4",
            description="Automation platform role.",
            discovered_at="2026-03-18T00:00:00+00:00",
            last_seen_at="2026-03-18T00:00:00+00:00",
        )

        self.assertTrue(passes_source_filters(matching_job, source))
        self.assertFalse(passes_source_filters(non_matching_job, source))

    def test_bucket_filter_defaults_to_technical_gate_only(self) -> None:
        source = JobSource(
            name="test-source",
            kind="lever",
            early_career_keywords=["intern", "graduate", "junior", "associate"],
            technical_keywords=["software engineer", "engineer", "developer"],
            title_exclude_keywords=["lead", "manager"],
        )
        job = JobRecord(
            external_id="7",
            source_name="test-source",
            company="Example",
            title="Engineer - Insights",
            location="Melbourne",
            url="https://example.com/jobs/7",
            description="Engineering role on product insights.",
            discovered_at="2026-03-18T00:00:00+00:00",
            last_seen_at="2026-03-18T00:00:00+00:00",
        )

        self.assertTrue(passes_source_filters(job, source))

    def test_score_job_penalizes_non_early_career_lead_roles(self) -> None:
        profile = CandidateProfile(
            first_name="Anh",
            last_name="Bui",
            email="anh@example.com",
            preferred_locations=["Melbourne"],
            preferred_companies=["Culture Amp"],
            target_keywords=["software engineer", "backend", "intern", "graduate"],
            exclude_keywords=["lead", "manager", "senior"],
        )
        job = JobRecord(
            external_id="5",
            source_name="greenhouse",
            company="Culture Amp",
            title="Lead Automation Engineer",
            location="Melbourne",
            url="https://example.com/jobs/5",
            description="Engineering role for automation systems.",
            discovered_at="2026-03-18T00:00:00+00:00",
            last_seen_at="2026-03-18T00:00:00+00:00",
        )

        result = score_job(job, profile)

        self.assertLessEqual(result.score, 20)
        self.assertTrue(any("no early-career signal" in reason for reason in result.reasons))

    def test_word_boundary_matching_does_not_treat_interested_as_intern(self) -> None:
        source = JobSource(
            name="test-source",
            kind="greenhouse",
            early_career_keywords=["intern"],
            technical_keywords=["engineer"],
        )
        job = JobRecord(
            external_id="6",
            source_name="test-source",
            company="Example",
            title="Product Designer",
            location="Melbourne",
            url="https://example.com/jobs/6",
            description="We strongly encourage you to apply if you're interested and partner with engineers.",
            discovered_at="2026-03-18T00:00:00+00:00",
            last_seen_at="2026-03-18T00:00:00+00:00",
        )

        self.assertFalse(passes_source_filters(job, source))

    def test_build_context_selects_resume_variant_from_rules(self) -> None:
        profile = CandidateProfile(
            first_name="Anh",
            last_name="Bui",
            assets={
                "resume": "/tmp/resume_general.pdf",
                "resume_backend": "/tmp/resume_backend.pdf",
            },
            resume_rules=[
                {
                    "asset": "resume_backend",
                    "keywords": ["backend", "distributed systems"],
                }
            ],
        )
        job = {
            "title": "Backend Intern",
            "company": "Example",
            "description": "Work on backend platform APIs.",
        }

        context = build_context(job, profile)

        self.assertEqual(context["profile"]["selected_assets"]["resume"], "/tmp/resume_backend.pdf")
        self.assertEqual(context["profile"]["selected_assets"]["resume_key"], "resume_backend")

    def test_workflow_compatibility_rejects_custom_host_for_greenhouse_workflow(self) -> None:
        workflow = WorkflowConfig(name="greenhouse-basic", steps=[])
        job = {
            "url": "https://optiver.com/working-at-optiver/career-opportunities/7985973002/?gh_jid=7985973002"
        }

        with self.assertRaises(ValueError):
            validate_workflow_compatibility(job, workflow)


if __name__ == "__main__":
    unittest.main()
