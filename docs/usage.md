# Usage Guide

## Step 1 — Build Your Profile

Initialize basic settings (partial profiles are supported) and/or ingest documents:

```bash
resumeio init-profile --full-name "Alex Rivera" --profession "Data Analytics" --target-roles "Data Analyst,Business Analyst"
resumeio ingest my_resume.pdf linkedin_positions.csv
```

Inspect staged facts and resolve any conflicts:

```bash
resumeio staging-report <batch_id>
resumeio resolve-conflict <batch_id> <conflict_id> accepted_incoming
resumeio approve <batch_id> <pending_id>
```

## Step 2 — Evaluate an Opportunity

```bash
resumeio apply --slug acme-data-analyst --file job_posting.md
resumeio show-assessment --slug acme-data-analyst
```

If **Opportunity Conditions to Review** appears, answer once:

```bash
resumeio answer-eligibility --slug acme-data-analyst --answer "Yes, proceed"
```

## Step 3 — Generate or Reuse a Tailored Resume

Once `gate_passed` is `true`, review `assessment.md` and approve generation:

```bash
resumeio apply --slug acme-data-analyst --use-existing --approve
```

Or reuse a verified Resume Bank variant:

```bash
resumeio resume-bank-match --slug acme-data-analyst
resumeio apply --slug acme-data-analyst --use-existing --reuse-variant <variant_id> --approve
```

## Step 4 — Track Applications & Prepare for Interviews

```bash
resumeio update-application --slug acme-data-analyst --status applied --applied-date 2026-12-16 --follow-up-date 2026-12-23
resumeio add-interview-stage --slug acme-data-analyst --stage "Hiring Manager Screen" --date 2026-12-20
resumeio interview-prep --slug acme-data-analyst
resumeio applications
```
