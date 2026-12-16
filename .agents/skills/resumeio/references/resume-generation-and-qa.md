# Resume Generation, QA & Resume Bank

## Authoritative Sources & Gate

- Build every new tailored resume directly from the user's verified `CareerProfile` and Fact Bank—never require an archival Master Resume as a template or source.
- Require explicit user approval (`--approve`) AND `gate_passed == true` (`competitiveness_score >= min_threshold` and `opportunity_eligibility == "eligible"`).

## Resume Quality Assurance (`qa_report_vN.yaml`)

Every generated resume automatically runs checks for:
- Factual accuracy, dates, titles, and unsupported or rejected/outdated claims
- Relevance to the target JD
- Grammar, readability, and natural human phrasing (`humanize.py`)
- Repetition (duplicate bullets or overused verb openers)
- Formatting consistency and single-column ATS readability (verified with `pypdf` when PDF is exported)
- Appropriate length and section completeness
- **Strict internal metadata exclusion:** never emit scores, eligibility status, skill selection counts, Resume Bank notes, generation instructions, audit notes, or Master Profile/Master Resume references.

## Resume Bank (`resume-bank/`)

- Stores versioned tailored variants (`v1`, `v2`, ...) in `resume-bank/registry.yaml` without overwriting prior outputs.
- Before reusing an existing variant (`--reuse-variant`), Resumeio verifies that none of its claims or skills have since been marked `rejected_or_outdated` or removed from the profile.
