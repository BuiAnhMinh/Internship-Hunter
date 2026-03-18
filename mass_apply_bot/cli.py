from __future__ import annotations

import argparse
import textwrap
from pathlib import Path

from .apply import build_context, run_workflow, validate_workflow_compatibility
from .config import load_profile, load_sources, load_workflow
from .discovery import discover_jobs
from .models import JOB_STATUSES
from .storage import JobStore


def _default_db_path() -> str:
    return str(Path("data/jobs.db").resolve())


def _print_jobs(rows: list[dict[str, object]]) -> None:
    if not rows:
        print("No jobs found.")
        return
    header = f"{'ID':<4} {'Score':<6} {'Status':<12} {'Company':<22} {'Title':<34} {'Location'}"
    print(header)
    print("-" * len(header))
    for row in rows:
        title = textwrap.shorten(str(row["title"]), width=34, placeholder="...")
        company = textwrap.shorten(str(row["company"]), width=22, placeholder="...")
        location = textwrap.shorten(str(row["location"]), width=28, placeholder="...")
        print(
            f"{row['id']:<4} {row['score']:<6.1f} {row['status']:<12} "
            f"{company:<22} {title:<34} {location}"
        )


def _cmd_discover(args: argparse.Namespace) -> int:
    store = JobStore(args.db)
    sources = load_sources(args.sources)
    profile = load_profile(args.profile)
    result = discover_jobs(store, sources, profile)
    print(f"Discovered {result.discovered} jobs. Inserted {result.inserted}, updated {result.updated}.")
    if result.errors:
        print("Source errors:")
        for error in result.errors:
            print(f"- {error}")
        return 1
    return 0


def _cmd_list(args: argparse.Namespace) -> int:
    store = JobStore(args.db)
    rows = store.list_jobs(status=args.status, limit=args.limit, min_score=args.min_score, company=args.company)
    _print_jobs(rows)
    return 0


def _cmd_show(args: argparse.Namespace) -> int:
    store = JobStore(args.db)
    job = store.get_job(args.job_id)
    if not job:
        print(f"Job {args.job_id} was not found.")
        return 1
    for key in [
        "id",
        "company",
        "title",
        "location",
        "source_name",
        "status",
        "score",
        "applied_at",
        "submission_state",
        "last_workflow",
        "last_resume_key",
        "contact",
        "notes",
        "url",
        "score_explanation",
    ]:
        print(f"{key}: {job.get(key, '')}")
    if args.description:
        print("description:")
        print(job.get("description", ""))
    return 0


def _cmd_update_status(args: argparse.Namespace) -> int:
    store = JobStore(args.db)
    store.update_status(args.job_id, args.status, note=args.note, contact=args.contact)
    print(f"Updated job {args.job_id} to {args.status}.")
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    store = JobStore(args.db)
    output_path = Path(args.output)
    if output_path.suffix.lower() == ".xlsx":
        output = store.export_xlsx(output_path)
    else:
        output = store.export_csv(output_path)
    print(f"Exported tracker to {output}")
    return 0


def _cmd_stats(args: argparse.Namespace) -> int:
    store = JobStore(args.db)
    stats = store.stats()
    print(f"Total jobs: {stats['total']}")
    print(f"Average score: {stats['avg_score']}")
    if stats["by_status"]:
        print("By status:")
        for row in stats["by_status"]:
            print(f"- {row['status']}: {row['count']}")
    return 0


def _cmd_apply(args: argparse.Namespace) -> int:
    store = JobStore(args.db)
    job = store.get_job(args.job_id)
    if not job:
        print(f"Job {args.job_id} was not found.")
        return 1
    profile = load_profile(args.profile)
    workflow = load_workflow(args.workflow)
    validate_workflow_compatibility(job, workflow)
    context = build_context(job, profile)
    logs = run_workflow(
        job=job,
        profile=profile,
        workflow=workflow,
        headed=args.headed,
        slow_ms=args.slow_ms,
        dry_run=args.dry_run,
    )
    for entry in logs:
        print(entry)
    if not args.dry_run:
        selected_assets = context["profile"].get("selected_assets", {})
        store.record_application_run(
            args.job_id,
            workflow_name=workflow.name,
            submission_state="submitted" if args.mark_applied else "reviewed",
            application_details={
                "resume_key": selected_assets.get("resume_key", ""),
                "resume_path": selected_assets.get("resume", ""),
                "cover_letter_path": selected_assets.get("cover_letter", ""),
                "workflow": workflow.name,
            },
        )
    if args.mark_applied and not args.dry_run:
        store.update_status(args.job_id, "applied", note="Applied via Playwright workflow")
        print(f"Marked job {args.job_id} as applied.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Personal mass application bot")
    subparsers = parser.add_subparsers(dest="command", required=True)

    discover_parser = subparsers.add_parser("discover", help="Fetch jobs from configured sources")
    discover_parser.add_argument("--sources", required=True, help="Path to sources JSON config")
    discover_parser.add_argument("--profile", required=True, help="Path to candidate profile JSON")
    discover_parser.add_argument("--db", default=_default_db_path(), help="Path to SQLite database")
    discover_parser.set_defaults(func=_cmd_discover)

    list_parser = subparsers.add_parser("list", help="List tracked jobs")
    list_parser.add_argument("--db", default=_default_db_path(), help="Path to SQLite database")
    list_parser.add_argument("--status", choices=sorted(JOB_STATUSES), help="Filter by status")
    list_parser.add_argument("--limit", type=int, default=25, help="Maximum number of jobs to show")
    list_parser.add_argument("--min-score", type=float, default=0, help="Minimum score to include")
    list_parser.add_argument("--company", default="", help="Case-insensitive company filter")
    list_parser.set_defaults(func=_cmd_list)

    show_parser = subparsers.add_parser("show", help="Show one job")
    show_parser.add_argument("job_id", type=int, help="Database id for the job")
    show_parser.add_argument("--db", default=_default_db_path(), help="Path to SQLite database")
    show_parser.add_argument("--description", action="store_true", help="Print full job description")
    show_parser.set_defaults(func=_cmd_show)

    update_parser = subparsers.add_parser("update-status", help="Update one job status")
    update_parser.add_argument("job_id", type=int, help="Database id for the job")
    update_parser.add_argument("status", choices=sorted(JOB_STATUSES), help="New job status")
    update_parser.add_argument("--db", default=_default_db_path(), help="Path to SQLite database")
    update_parser.add_argument("--note", default="", help="Status note")
    update_parser.add_argument("--contact", default="", help="Recruiter or contact name")
    update_parser.set_defaults(func=_cmd_update_status)

    export_parser = subparsers.add_parser("export", help="Export jobs to CSV or XLSX")
    export_parser.add_argument("--db", default=_default_db_path(), help="Path to SQLite database")
    export_parser.add_argument("--output", required=True, help="Output CSV path")
    export_parser.set_defaults(func=_cmd_export)

    stats_parser = subparsers.add_parser("stats", help="Show tracker stats")
    stats_parser.add_argument("--db", default=_default_db_path(), help="Path to SQLite database")
    stats_parser.set_defaults(func=_cmd_stats)

    apply_parser = subparsers.add_parser("apply", help="Run a configured Playwright workflow")
    apply_parser.add_argument("job_id", type=int, help="Database id for the job")
    apply_parser.add_argument("--db", default=_default_db_path(), help="Path to SQLite database")
    apply_parser.add_argument("--profile", required=True, help="Path to candidate profile JSON")
    apply_parser.add_argument("--workflow", required=True, help="Path to workflow JSON")
    apply_parser.add_argument("--headed", action="store_true", help="Run with a visible browser")
    apply_parser.add_argument("--slow-ms", type=int, default=0, help="Playwright slow_mo value in ms")
    apply_parser.add_argument("--dry-run", action="store_true", help="Render workflow without launching a browser")
    apply_parser.add_argument("--mark-applied", action="store_true", help="Set tracker status to applied on success")
    apply_parser.set_defaults(func=_cmd_apply)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return args.func(args)
