# CLI Reference

Invoke the engine via `resumeio` or `python -m resumeio`.

## Global Options

- `--version`: Print installed Resumeio version.
- `--workspace <path>`: Override the isolated workspace directory (defaults to `$RESUMEIO_WORKSPACE` or `~/.resumeio/workspace`).

## Workspace & Profile Commands

| Command | Description |
| :--- | :--- |
| `resumeio init-workspace` | Create isolated user workspace directories (`0o700`) and `config.yaml` |
| `resumeio init-profile [options]` | Initialize or update contact details, summary, target roles, preferences, and threshold |
| `resumeio configure-style [options]` | Set `classic_clean` / `modern_editorial`, paper size, accent color, `max_skills`, `include_projects` |
| `resumeio status` | Show profile completeness, missing sections, and 5-state fact counts |

## Ingestion & Fact Bank Commands

| Command | Description |
| :--- | :--- |
| `resumeio ingest <files...> [--batch-id ID]` | Copy sources read-only (`0o444`) and extract pending facts into staging |
| `resumeio staging-report <batch_id>` | Print diagnostics, pending facts, duplicates, and conflicts |
| `resumeio resolve-conflict <batch_id> <conflict_id> <resolution>` | Resolve conflict (`kept_existing`, `accepted_incoming`, `kept_both`, `rejected`) |
| `resumeio approve <batch_id> <pending_id> [--unverified]` | Approve pending fact into `knowledge-base/facts/` |
| `resumeio reject <batch_id> <pending_id>` | Reject pending fact |
| `resumeio set-fact-status <record_id> <status>` | Update `FactStatus` (`verified`, `user_provided_unverified`, `pending_confirmation`, `conflicting`, `rejected_or_outdated`) |

## Job Evaluation, Resume Generation & Tracking Commands

| Command | Description |
| :--- | :--- |
| `resumeio apply --slug <slug> (--file \| --url \| --text)` | Run intake, company research, scoring, and Resume Bank match (stops before generation) |
| `resumeio apply --slug <slug> --use-existing --approve` | Generate fresh tailored HTML + PDF resume after passing gate |
| `resumeio apply --slug <slug> --use-existing --reuse-variant <id> --approve` | Reuse a verified Resume Bank variant |
| `resumeio evaluate-intake --slug <slug> (--file \| --url \| --text)` | Capture and parse a job description under `applications/<slug>/` |
| `resumeio score-opportunity --slug <slug>` | Evaluate requirements, evidence, 1–10 score, and gate |
| `resumeio generate-tailored --slug <slug> --approve` | Generate an approved tailored resume for an evaluated opportunity |
| `resumeio show-assessment --slug <slug>` | Display `applications/<slug>/assessment.md` |
| `resumeio answer-eligibility --slug <slug> --answer "<Yes, proceed\|No, skip\|I need more information>"` | Record consolidated condition decision |
| `resumeio record-company --slug <slug> (--file \| --fetch-url)` | Record structured or public HTTPS company research |
| `resumeio resume-bank-match --slug <slug>` | Compare opportunity against tailored Resume Bank variants |
| `resumeio applications` | List all tracked applications |
| `resumeio update-application --slug <slug> [--status ... --applied-date ... --follow-up-date ...]` | Update tracking status, dates, outcome, and notes |
| `resumeio add-interview-stage --slug <slug> --stage <name> [--date ... --status ...]` | Log an interview stage |
| `resumeio interview-prep --slug <slug>` | Generate `interview_prep.md` and `interview_prep.yaml` |
