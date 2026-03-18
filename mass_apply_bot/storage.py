from __future__ import annotations

import csv
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .models import JOB_STATUSES, JobRecord


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobStore:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = str(Path(db_path).expanduser().resolve())
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._ensure_schema()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _ensure_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    external_id TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    company TEXT NOT NULL,
                    title TEXT NOT NULL,
                    location TEXT NOT NULL DEFAULT '',
                    url TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    discovered_at TEXT NOT NULL,
                    last_seen_at TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'not_applied',
                    score REAL NOT NULL DEFAULT 0,
                    score_explanation TEXT NOT NULL DEFAULT '',
                    notes TEXT NOT NULL DEFAULT '',
                    contact TEXT NOT NULL DEFAULT '',
                    applied_at TEXT,
                    last_workflow TEXT NOT NULL DEFAULT '',
                    last_resume_key TEXT NOT NULL DEFAULT '',
                    last_resume_path TEXT NOT NULL DEFAULT '',
                    last_cover_letter_path TEXT NOT NULL DEFAULT '',
                    submission_state TEXT NOT NULL DEFAULT '',
                    application_details_json TEXT NOT NULL DEFAULT '{}',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    UNIQUE(source_name, external_id)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS job_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    job_id INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(job_id) REFERENCES jobs(id)
                )
                """
            )
            self._ensure_column(conn, "jobs", "last_workflow", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "jobs", "last_resume_key", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "jobs", "last_resume_path", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "jobs", "last_cover_letter_path", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "jobs", "submission_state", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "jobs", "application_details_json", "TEXT NOT NULL DEFAULT '{}'")

    def _ensure_column(self, conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
        rows = conn.execute(f"PRAGMA table_info({table})").fetchall()
        existing_columns = {row["name"] for row in rows}
        if column not in existing_columns:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    def upsert_jobs(self, jobs: list[JobRecord]) -> dict[str, int]:
        inserted = 0
        updated = 0
        with self._connect() as conn:
            for job in jobs:
                existing = conn.execute(
                    "SELECT id FROM jobs WHERE source_name = ? AND external_id = ?",
                    (job.source_name, job.external_id),
                ).fetchone()
                if existing is None:
                    inserted += 1
                else:
                    updated += 1
                conn.execute(
                    """
                    INSERT INTO jobs (
                        external_id,
                        source_name,
                        company,
                        title,
                        location,
                        url,
                        description,
                        discovered_at,
                        last_seen_at,
                        status,
                        score,
                        score_explanation,
                        notes,
                        contact,
                        applied_at,
                        metadata_json
                    ) VALUES (
                        :external_id,
                        :source_name,
                        :company,
                        :title,
                        :location,
                        :url,
                        :description,
                        :discovered_at,
                        :last_seen_at,
                        :status,
                        :score,
                        :score_explanation,
                        :notes,
                        :contact,
                        :applied_at,
                        :metadata_json
                    )
                    ON CONFLICT(source_name, external_id) DO UPDATE SET
                        company = excluded.company,
                        title = excluded.title,
                        location = excluded.location,
                        url = excluded.url,
                        description = excluded.description,
                        last_seen_at = excluded.last_seen_at,
                        score = excluded.score,
                        score_explanation = excluded.score_explanation,
                        metadata_json = excluded.metadata_json
                    """,
                    {
                        **job.to_db_params(),
                        "metadata_json": json.dumps(job.metadata, ensure_ascii=True),
                    },
                )
        return {"inserted": inserted, "updated": updated}

    def list_jobs(
        self,
        *,
        status: str | None = None,
        limit: int = 50,
        min_score: float = 0,
        company: str = "",
    ) -> list[dict[str, Any]]:
        query = """
            SELECT id, company, title, location, score, status, source_name, url, applied_at
            FROM jobs
            WHERE score >= ?
        """
        params: list[Any] = [min_score]
        if status:
            query += " AND status = ?"
            params.append(status)
        if company:
            query += " AND lower(company) LIKE ?"
            params.append(f"%{company.lower()}%")
        query += " ORDER BY score DESC, last_seen_at DESC LIMIT ?"
        params.append(limit)
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [dict(row) for row in rows]

    def get_job(self, job_id: int) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        return dict(row) if row else None

    def update_status(
        self,
        job_id: int,
        status: str,
        *,
        note: str = "",
        contact: str = "",
        applied_at: str | None = None,
    ) -> None:
        if status not in JOB_STATUSES:
            raise ValueError(f"Invalid status '{status}'. Expected one of: {sorted(JOB_STATUSES)}")
        current_job = self.get_job(job_id)
        if current_job is None:
            raise ValueError(f"Job {job_id} was not found")
        if status == "applied" and not applied_at:
            applied_at = current_job.get("applied_at") or utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET status = ?, contact = CASE WHEN ? = '' THEN contact ELSE ? END,
                    notes = CASE WHEN ? = '' THEN notes ELSE ? END,
                    applied_at = COALESCE(?, applied_at)
                WHERE id = ?
                """,
                (status, contact, contact, note, note, applied_at, job_id),
            )
            conn.execute(
                """
                INSERT INTO job_events (job_id, status, note, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (job_id, status, note, utc_now_iso()),
            )

    def export_csv(self, output_path: str | Path) -> Path:
        output = Path(output_path).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT
                    id,
                    company,
                    title,
                    location,
                    source_name,
                    score,
                    status,
                    applied_at,
                    submission_state,
                    last_resume_key,
                    contact,
                    notes,
                    url
                FROM jobs
                ORDER BY score DESC, company ASC
                """
            ).fetchall()
        fieldnames = [column for column in rows[0].keys()] if rows else [
            "id",
            "company",
            "title",
            "location",
            "source_name",
            "score",
            "status",
            "applied_at",
            "submission_state",
            "last_resume_key",
            "contact",
            "notes",
            "url",
        ]
        with output.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=fieldnames)
            writer.writeheader()
            for row in rows:
                writer.writerow(dict(row))
        return output

    def export_xlsx(self, output_path: str | Path) -> Path:
        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill
            from openpyxl.utils import get_column_letter
        except ImportError as exc:
            raise RuntimeError("XLSX export requires openpyxl. Run `pip install -e .` first.") from exc

        output = Path(output_path).expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            job_rows = conn.execute(
                """
                SELECT
                    id,
                    company,
                    title,
                    location,
                    source_name,
                    score,
                    status,
                    applied_at,
                    submission_state,
                    last_resume_key,
                    contact,
                    notes,
                    url
                FROM jobs
                ORDER BY score DESC, company ASC
                """
            ).fetchall()
            event_rows = conn.execute(
                """
                SELECT
                    job_events.id,
                    job_events.job_id,
                    jobs.company,
                    jobs.title,
                    job_events.status,
                    job_events.note,
                    job_events.created_at
                FROM job_events
                JOIN jobs ON jobs.id = job_events.job_id
                ORDER BY job_events.created_at DESC
                """
            ).fetchall()

        workbook = Workbook()
        workbook.remove(workbook.active)

        status_fills = {
            "not_applied": "FFF2CC",
            "applied": "FFE699",
            "oa_received": "DDEBF7",
            "interview": "9DC3E6",
            "final_round": "C6E0B4",
            "offer": "A9D18E",
            "rejected": "F4CCCC",
        }
        header_fill = PatternFill("solid", fgColor="1F4E78")
        header_font = Font(color="FFFFFF", bold=True)

        def write_sheet(title: str, rows: list[sqlite3.Row]) -> None:
            sheet = workbook.create_sheet(title)
            headers = [column for column in rows[0].keys()] if rows else [
                "id",
                "company",
                "title",
                "location",
                "source_name",
                "score",
                "status",
                "applied_at",
                "submission_state",
                "last_resume_key",
                "contact",
                "notes",
                "url",
            ]
            sheet.append(headers)
            for cell in sheet[1]:
                cell.fill = header_fill
                cell.font = header_font
            for row in rows:
                sheet.append([row[column] for column in headers])
            sheet.freeze_panes = "A2"
            sheet.auto_filter.ref = sheet.dimensions
            for column_index, header in enumerate(headers, start=1):
                max_length = len(header)
                for row_index in range(2, sheet.max_row + 1):
                    value = sheet.cell(row=row_index, column=column_index).value
                    if value is None:
                        continue
                    max_length = max(max_length, len(str(value)))
                sheet.column_dimensions[get_column_letter(column_index)].width = min(max_length + 2, 50)
            status_column_index = headers.index("status") + 1 if "status" in headers else 0
            if status_column_index:
                for row_index in range(2, sheet.max_row + 1):
                    status_value = str(sheet.cell(row=row_index, column=status_column_index).value or "")
                    fill_color = status_fills.get(status_value)
                    if fill_color:
                        sheet.cell(row=row_index, column=status_column_index).fill = PatternFill("solid", fgColor=fill_color)

        write_sheet("All Jobs", job_rows)
        write_sheet("Active", [row for row in job_rows if row["status"] not in {"rejected", "offer"}])
        write_sheet("Applied", [row for row in job_rows if row["status"] in {"applied", "oa_received"}])
        write_sheet(
            "Interviews",
            [row for row in job_rows if row["status"] in {"interview", "final_round", "offer"}],
        )
        write_sheet("Rejected", [row for row in job_rows if row["status"] == "rejected"])

        events_sheet = workbook.create_sheet("Events")
        event_headers = [column for column in event_rows[0].keys()] if event_rows else [
            "id",
            "job_id",
            "company",
            "title",
            "status",
            "note",
            "created_at",
        ]
        events_sheet.append(event_headers)
        for cell in events_sheet[1]:
            cell.fill = header_fill
            cell.font = header_font
        for row in event_rows:
            events_sheet.append([row[column] for column in event_headers])
        events_sheet.freeze_panes = "A2"
        events_sheet.auto_filter.ref = events_sheet.dimensions
        for column_index, header in enumerate(event_headers, start=1):
            max_length = len(header)
            for row_index in range(2, events_sheet.max_row + 1):
                value = events_sheet.cell(row=row_index, column=column_index).value
                if value is None:
                    continue
                max_length = max(max_length, len(str(value)))
            events_sheet.column_dimensions[get_column_letter(column_index)].width = min(max_length + 2, 50)

        workbook.save(output)
        return output

    def record_application_run(
        self,
        job_id: int,
        *,
        workflow_name: str,
        submission_state: str,
        application_details: dict[str, Any],
    ) -> None:
        current_job = self.get_job(job_id)
        if current_job is None:
            raise ValueError(f"Job {job_id} was not found")
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE jobs
                SET
                    last_workflow = ?,
                    last_resume_key = ?,
                    last_resume_path = ?,
                    last_cover_letter_path = ?,
                    submission_state = ?,
                    application_details_json = ?
                WHERE id = ?
                """,
                (
                    workflow_name,
                    application_details.get("resume_key", ""),
                    application_details.get("resume_path", ""),
                    application_details.get("cover_letter_path", ""),
                    submission_state,
                    json.dumps(application_details, ensure_ascii=True),
                    job_id,
                ),
            )
            conn.execute(
                """
                INSERT INTO job_events (job_id, status, note, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (
                    job_id,
                    current_job.get("status", "not_applied"),
                    f"workflow={workflow_name}; submission_state={submission_state}",
                    utc_now_iso(),
                ),
            )

    def stats(self) -> dict[str, Any]:
        with self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) AS count FROM jobs").fetchone()["count"]
            avg_score = conn.execute("SELECT COALESCE(AVG(score), 0) AS value FROM jobs").fetchone()["value"]
            by_status = conn.execute(
                "SELECT status, COUNT(*) AS count FROM jobs GROUP BY status ORDER BY count DESC, status ASC"
            ).fetchall()
        return {
            "total": total,
            "avg_score": round(float(avg_score or 0), 2),
            "by_status": [dict(row) for row in by_status],
        }
