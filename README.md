# Mass Apply Bot

This repo is a pragmatic MVP for a personal internship application pipeline:

1. Discover jobs from public ATS feeds.
2. Score and deduplicate them against your profile.
3. Track everything in SQLite.
4. Run configurable Playwright workflows for semi-automated submissions.

It is intentionally opinionated:

- Direct scraping for LinkedIn, Seek, and Indeed is not included.
- There is no CAPTCHA solving, stealth browsering, or anti-bot bypass.
- The application runner is config-driven so you can support boards you are allowed to automate.

## What It Supports

- `greenhouse` sources
- `lever` sources
- `json_feed` sources for any public JSON endpoint you can map
- SQLite job tracker with status history
- CSV and XLSX export for Sheets/Excel
- Automatic `.env` loading for config values
- Canonical candidate profile fields for address, links, work rights, education, and preferences
- Resume variant selection based on job keywords
- Review-oriented workflow steps like field extraction and pause before submit
- Playwright workflow runner with reusable placeholders

## Quick Start

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
playwright install chromium
```

Copy the sample configs and edit them:

```bash
cp config/profile.example.json config/profile.json
cp config/sources.example.json config/sources.json
cp workflows/greenhouse_basic.example.json workflows/greenhouse_basic.json
```

Fill in your details and resume paths. Environment variables inside JSON values are expanded automatically, so `${APPLY_EMAIL}` works.
Put your files in `assets/`, for example `assets/resume.pdf`.
The loader now reads `.env` and `.env.local` automatically from the repo root or parent folders near your config file.

## Discover Jobs

```bash
python -m mass_apply_bot discover \
  --sources config/sources.json \
  --profile config/profile.json \
  --db data/jobs.db
```

List and inspect jobs:

```bash
python -m mass_apply_bot list --db data/jobs.db --limit 20 --min-score 25
python -m mass_apply_bot show 12 --db data/jobs.db
python -m mass_apply_bot stats --db data/jobs.db
```

Export to CSV or XLSX:

```bash
python -m mass_apply_bot export --db data/jobs.db --output data/jobs.csv
python -m mass_apply_bot export --db data/jobs.db --output data/jobs.xlsx
```

Update application status:

```bash
python -m mass_apply_bot update-status 12 applied --db data/jobs.db --note "Submitted on company site"
```

## Run an Application Workflow

Use a site-specific workflow file once you have working selectors:

```bash
python -m mass_apply_bot apply 12 \
  --db data/jobs.db \
  --profile config/profile.json \
  --workflow workflows/greenhouse_basic.json \
  --headed \
  --slow-ms 150
```

To dry-run the workflow without opening a browser:

```bash
python -m mass_apply_bot apply 12 \
  --db data/jobs.db \
  --profile config/profile.json \
  --workflow workflows/greenhouse_basic.json \
  --dry-run
```

If the run completed successfully and you want to mark it in the tracker:

```bash
python -m mass_apply_bot apply 12 \
  --db data/jobs.db \
  --profile config/profile.json \
  --workflow workflows/greenhouse_basic.json \
  --mark-applied
```

## Source Config Format

`config/sources.json`

```json
{
  "sources": [
    {
      "name": "cultureamp-greenhouse",
      "kind": "greenhouse",
      "identifier": "cultureamp",
      "company": "Culture Amp",
      "location_filters": ["Melbourne", "Victoria", "Remote"],
      "early_career_keywords": ["intern", "internship", "graduate", "grad", "junior", "associate", "new grad"],
      "technical_keywords": ["software engineer", "software developer", "backend engineer", "frontend engineer", "engineer", "developer"],
      "title_exclude_keywords": ["senior", "staff", "principal", "manager", "lead", "director", "architect"],
      "exclude_keywords": ["sales", "marketing", "account executive", "recruiter"]
    },
    {
      "name": "myob-lever",
      "kind": "lever",
      "identifier": "myob-2",
      "company": "MYOB",
      "location_filters": ["Melbourne", "Victoria", "Remote"],
      "early_career_keywords": ["intern", "internship", "graduate", "grad", "junior", "associate", "new grad"],
      "technical_keywords": ["software engineer", "software developer", "backend engineer", "frontend engineer", "engineer", "developer"],
      "title_exclude_keywords": ["senior", "staff", "principal", "manager", "lead", "director", "architect"],
      "exclude_keywords": ["sales", "marketing", "account executive", "recruiter"]
    }
  ]
}
```

The source filter logic treats these as eligibility gates:

- `technical_keywords`: at least one should match somewhere in the title or description
- `title_exclude_keywords`: any match in the title blocks the role
- `exclude_keywords`: broader hard excludes across title, location, and description
- `early_career_keywords`: used by scoring by default, not as a hard filter

If you want internship or graduate matching to become a hard filter again, set:

```json
"require_early_career_match": true
```

If you still use the older `include_keywords` field, the loader keeps it working as a fallback.

## Canonical Profile Format

The profile supports nested structured data, not just flat answers. Common workflow placeholders:

- `profile.fields.linkedin_url`
- `profile.fields.work_authorization_au`
- `profile.fields.city`
- `profile.question_bank.why_company_short`
- `profile.selected_assets.resume`

`profile.selected_assets.resume` is chosen automatically from `resume_rules` when a job matches configured keywords.

## Workflow Format

Each workflow is a JSON list of steps. Supported actions:

- `goto`
- `wait_for`
- `assert_visible`
- `fill`
- `fill_canonical`
- `click`
- `upload`
- `select`
- `check`
- `press`
- `screenshot`
- `extract_fields`
- `pause_for_review`
- `sleep`

Template placeholders can reference:

- `job.*`
- `profile.*`
- `profile.assets.*`
- `profile.selected_assets.*`
- `profile.fields.*`
- `profile.question_bank.*`
- `profile.answers.*`

Example:

```json
{
  "name": "greenhouse-basic",
  "steps": [
    {"action": "goto", "value": "{job.url}"},
    {"action": "extract_fields", "value": "data/screenshots/{job.id}-fields.json"},
    {"action": "fill", "selector": "#first_name", "value": "{profile.first_name}"},
    {"action": "upload", "selector": "input[type='file']", "value": "{profile.selected_assets.resume}"},
    {"action": "pause_for_review", "value": "Review the form, then press Enter to continue."}
  ]
}
```

## Notes

- Public ATS APIs are usually more reliable than scraping search engines or logged-in job boards.
- For Melbourne and Victoria internship hunting, you will get better results by tracking company boards directly.
- The runner is intentionally semi-automated. Full auto-submit across arbitrary sites is brittle and will fail without per-site maintenance.
- SQLite remains the source of truth. Excel export is for review and reporting.
- `config/sources.example.json` is intended to contain live supported examples. If a company uses a custom careers site like Canva's current `lifeatcanva.com`, it will need a new scraper/source type instead of the built-in `greenhouse` or `lever` adapters.
