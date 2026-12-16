# Career Profile Setup Guide

## Supported Inputs

You can populate your profile progressively using:
- Existing resumes (`.pdf`, `.docx`, `.md`, `.txt`)
- LinkedIn exports (`.csv` files such as `Positions.csv`, `Education.csv`, `Skills.csv`, or structured `.json`)
- AI conversation exports (ChatGPT, Claude, or Gemini `.json` exports)
- Direct CLI/conversational entry (`resumeio init-profile`)

## Claim Verification Lifecycle

Every claim is stored with one explicit status:
- `verified` — Backed by primary document or explicit user confirmation
- `user_provided_unverified` — Entered directly by you without primary source verification yet
- `pending_confirmation` — Extracted into staging waiting for your approval
- `conflicting` — Contradicts an existing or same-batch record; must be resolved before approval
- `rejected_or_outdated` — Excluded from scoring and resumes

## Separation of Employment vs. Projects

- Employment roles and achievements live in `knowledge-base/facts/roles.yaml` and `achievements.yaml`.
- Independent, personal, open-source, hackathon, or academic projects live in `knowledge-base/facts/projects.yaml`.
- By default, projects inform opportunity scoring (`supporting_project`) without cluttering experience sections; students and career starters can enable `include_projects_section` (and Resumeio enables it automatically if no employment history exists).
