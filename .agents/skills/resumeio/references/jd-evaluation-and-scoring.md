# Job Description Evaluation & Competitiveness Scoring

## JD Intake & Company Research

- Accept pasted text (`--text`), local documents (`.txt`, `.md`, `.pdf`, `.docx` via `--file`), or public `https://` URLs (`--url`).
- Never bypass login walls, CAPTCHAs, or paywalls. If fetch fails or returns gated content, ask the user to paste the job description.
- Record company research (`record-company`) with `source_url`, `retrieved_at`, and `excerpt`, keeping `verified_facts` strictly separate from `assumptions` and `unknowns`. Company prestige earns **0 points**.

## Competitiveness Scoring Methodology

Default weights (configurable in `profile.yaml`):
- **Essential requirements and role fit:** `35%`
- **Skills and tools:** `20%`
- **Scope, deliverables and experience depth:** `20%`
- **Arrangement, engagement and location:** `15%` *(missing employer info uses a neutral baseline and never reduces the score)*
- **Preferred requirements and company/role fit:** `10%`

## Evidence Tiers

- `direct_experience`: Backed by verified employment or independent freelance achievements.
- `supporting_project`: Backed by independent/portfolio Project Fact Bank evidence.
- `transferable_skill`: Present in approved skills, education, or certifications without a specific work bullet yet.
- `missing_evidence`: Not logged in profile yet. **Never** auto-treated as a confirmed gap and **never** triggers the 7.5 cap.
- `confirmed_gap`: Verified absence of a required skill/experience/years requirement. A confirmed gap on a hard essential requirement caps the competitiveness score at **7.5 / 10.0**.

Default threshold: **7.0 / 10.0** (configurable per user).
