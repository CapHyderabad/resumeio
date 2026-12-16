# Fact Verification & Evidence Management

## Five Claim Statuses

Every record in `knowledge-base/` carries one explicit `fact_status`:
1. `verified`: Confirmed by source document or explicit user verification.
2. `user_provided_unverified`: Provided directly by the user without primary documentation yet.
3. `pending_confirmation`: Extracted into staging (`knowledge-base/staging/`) awaiting user review.
4. `conflicting`: Contradicts another record (e.g., differing employment dates, job titles, or achievement metrics).
5. `rejected_or_outdated`: Explicitly rejected or retired; excluded from resume generation and scoring.

## Strict Separation Rules

- **Employment vs. Projects:** Employment roles (`facts/roles.yaml`), their atomic achievements (`facts/achievements.yaml`), and freelance engagements (`facts/freelance.yaml`) remain strictly separate from independent/academic/portfolio projects (`facts/projects.yaml`).
- **Conflict Resolution:** When `ingest` detects differing dates, titles, or metrics, surface the `conflict_id` from `staging-report` and require `resolve-conflict` (`kept_existing`, `accepted_incoming`, `kept_both`, `rejected`) before promotion.
- **No Unverified Proficiency:** Skill depth defaults to `unknown` unless explicitly supplied by the user.
