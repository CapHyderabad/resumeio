# Changelog

All notable changes to Resumeio will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.1] - 2026-12-16

### Fixed
- Anchored root-level workspace ignore rules (`/knowledge-base/`, `/applications/`, `/resume-bank/`, `/config.yaml`) in `.gitignore` so the `resumeio/applications/` Python package is tracked in Git and included in fresh clones and built wheels.
- Added regression test verifying `resumeio.applications` and `resumeio.applications.tracker` importability and Git tracking.

## [0.1.0] - 2026-12-16

### Added
- Initial public foundation of Resumeio as a local-first, portable Agent Skill and Python core engine.
- Structured Career Profile & Fact Bank with 5 explicit claim statuses (`verified`, `user_provided_unverified`, `pending_confirmation`, `conflicting`, `rejected_or_outdated`), immutable source provenance, and conflict resolution.
- Multi-format document ingestion (`.pdf`, `.docx`, `.md`, `.txt`, `.csv`, ChatGPT/Claude/Gemini/LinkedIn `.json` exports).
- Profession-independent, extendable role taxonomy supporting Design, Software Engineering, Data & Analytics, Marketing, Product/Operations, and General/Early Career profiles.
- Safe public HTTPS job description intake and company research separation (`verified_facts` vs. `assumptions` vs. `unknowns`) with zero access-control bypassing.
- Weighted 1–10 competitiveness scoring (`35% / 20% / 20% / 15% / 10%`), configurable threshold (default `7.0`), `7.5` confirmed-gap cap, and distinct eligibility evaluation.
- Consolidated `Opportunity Conditions to Review` workflow with single 3-choice decision (`Yes, proceed`, `No, skip`, `I need more information`).
- Approval-gated tailored resume generation (`classic_clean` and `modern_editorial` templates), Humanize AI-writing lint, comprehensive Resume QA, ATS readability checks, and non-overwriting Resume Bank.
- Opportunity-specific Application Tracker (status, dates, interview stages, notes, outcomes, audit trail) and grounded Interview Preparation generator.
- Platform adapters and setup guides for Claude Code, Gemini CLI, Google Antigravity, OpenAI Codex, Cursor, and generic assistants.
- Synthetic test suite covering 5 distinct professional backgrounds and edge-case validation scenarios.
