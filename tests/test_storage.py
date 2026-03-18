import csv
import tempfile
import unittest
from pathlib import Path

from mass_apply_bot.models import JobRecord
from mass_apply_bot.storage import JobStore

try:
    from openpyxl import load_workbook
except ImportError:  # pragma: no cover
    load_workbook = None


class JobStoreTests(unittest.TestCase):
    def test_store_upsert_update_and_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_path = tmp_path / "jobs.db"
            csv_path = tmp_path / "jobs.csv"
            store = JobStore(db_path)

            job = JobRecord(
                external_id="abc123",
                source_name="lever",
                company="Example",
                title="Software Engineer Intern",
                location="Melbourne",
                url="https://example.com/jobs/abc123",
                description="Internship role",
                discovered_at="2026-03-18T00:00:00+00:00",
                last_seen_at="2026-03-18T00:00:00+00:00",
                score=42.0,
            )

            counts = store.upsert_jobs([job])
            self.assertEqual(counts["inserted"], 1)

            rows = store.list_jobs()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["status"], "not_applied")

            store.update_status(rows[0]["id"], "applied", note="Submitted manually")
            updated = store.get_job(rows[0]["id"])
            self.assertEqual(updated["status"], "applied")
            self.assertIsNotNone(updated["applied_at"])

            store.export_csv(csv_path)
            with csv_path.open(newline="", encoding="utf-8") as handle:
                data = list(csv.DictReader(handle))

            self.assertEqual(len(data), 1)
            self.assertEqual(data[0]["company"], "Example")

    def test_record_application_run_persists_resume_metadata(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_path = tmp_path / "jobs.db"
            store = JobStore(db_path)

            job = JobRecord(
                external_id="abc123",
                source_name="lever",
                company="Example",
                title="Software Engineer Intern",
                location="Melbourne",
                url="https://example.com/jobs/abc123",
                description="Internship role",
                discovered_at="2026-03-18T00:00:00+00:00",
                last_seen_at="2026-03-18T00:00:00+00:00",
                score=42.0,
            )
            store.upsert_jobs([job])
            row = store.list_jobs()[0]

            store.record_application_run(
                row["id"],
                workflow_name="greenhouse-basic",
                submission_state="reviewed",
                application_details={
                    "resume_key": "resume_backend",
                    "resume_path": "/tmp/resume_backend.pdf",
                    "cover_letter_path": "/tmp/cover_letter.pdf",
                },
            )

            updated = store.get_job(row["id"])
            self.assertEqual(updated["submission_state"], "reviewed")
            self.assertEqual(updated["last_resume_key"], "resume_backend")

    @unittest.skipUnless(load_workbook is not None, "openpyxl is not installed")
    def test_export_xlsx_creates_expected_sheets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp_dir:
            tmp_path = Path(tmp_dir)
            db_path = tmp_path / "jobs.db"
            xlsx_path = tmp_path / "jobs.xlsx"
            store = JobStore(db_path)

            store.upsert_jobs(
                [
                    JobRecord(
                        external_id="abc123",
                        source_name="lever",
                        company="Example",
                        title="Software Engineer Intern",
                        location="Melbourne",
                        url="https://example.com/jobs/abc123",
                        description="Internship role",
                        discovered_at="2026-03-18T00:00:00+00:00",
                        last_seen_at="2026-03-18T00:00:00+00:00",
                        score=42.0,
                    )
                ]
            )
            store.export_xlsx(xlsx_path)

            workbook = load_workbook(xlsx_path)
            self.assertIn("All Jobs", workbook.sheetnames)
            self.assertIn("Events", workbook.sheetnames)


if __name__ == "__main__":
    unittest.main()
